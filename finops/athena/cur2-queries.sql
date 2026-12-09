-- Week 9: Athena queries over the CUR 2.0 export (infra/bootstrap/finops.tf, enable_cur_export=true).
--
-- Setup, once:
--   1. Wait for the first export to land in s3://<cur_bucket>/cur2/sre-lab-cur2/data/ (up to 24 h).
--   2. Create the table with an AWS Glue crawler on that prefix, or with the DDL below.
--   3. Run these in the Athena console (workgroup "primary", or your own with a results bucket).
-- Athena charges per TB scanned: the export is Parquet and partitioned by billing period, so
-- always filter on billing_period to scan one month, not all of them.

-- ---------------------------------------------------------------------------------------------
-- 0. Table. CUR 2.0 writes Parquet under .../data/BILLING_PERIOD=YYYY-MM/
-- ---------------------------------------------------------------------------------------------
CREATE EXTERNAL TABLE IF NOT EXISTS cur2 (
  bill_billing_period_start_date      timestamp,
  line_item_usage_start_date          timestamp,
  line_item_usage_account_id          string,
  line_item_product_code              string,
  line_item_usage_type                string,
  line_item_operation                 string,
  line_item_resource_id               string,
  line_item_line_item_type            string,
  line_item_usage_amount              double,
  line_item_unblended_cost            double,
  line_item_net_unblended_cost        double,
  pricing_term                        string,
  product_region_code                 string,
  resource_tags                       map<string, string>,
  split_line_item_parent_resource_id  string,
  split_line_item_split_usage_ratio   double,
  split_line_item_split_cost          double,
  split_line_item_unused_cost         double
)
PARTITIONED BY (billing_period string)
STORED AS PARQUET
LOCATION 's3://REPLACE_WITH_CUR_BUCKET/cur2/sre-lab-cur2/data/'
TBLPROPERTIES ('projection.enabled' = 'true',
               'projection.billing_period.type' = 'date',
               'projection.billing_period.format' = 'yyyy-MM',
               'projection.billing_period.interval' = '1',
               'projection.billing_period.interval.unit' = 'MONTHS',
               'projection.billing_period.range' = '2026-01,NOW',
               'storage.location.template' = 's3://REPLACE_WITH_CUR_BUCKET/cur2/sre-lab-cur2/data/BILLING_PERIOD=${billing_period}/');

-- ---------------------------------------------------------------------------------------------
-- 1. This month by AWS service. Should match Cost Explorer's "Service" view to the cent
--    (unblended, before credits). If not: wrong month, or credits/tax filtered differently.
-- ---------------------------------------------------------------------------------------------
SELECT line_item_product_code AS service,
       ROUND(SUM(line_item_unblended_cost), 2) AS cost_usd
FROM cur2
WHERE billing_period = '2026-12'
  AND line_item_line_item_type NOT IN ('Credit', 'Refund', 'Tax')
GROUP BY 1
ORDER BY 2 DESC;

-- ---------------------------------------------------------------------------------------------
-- 2. By our Component tag, with the untagged remainder visible. In CUR 2.0 tags are one map
--    column; user tags are keyed "user_<tag key>" in lower case with ':' and '-' as '_'
--    (Component -> user_component, aws:eks:namespace -> aws_eks_namespace). Use element_at():
--    map['key'] fails the whole query when a row lacks the key. A tag only appears here after
--    it is activated as a cost allocation tag. Not sure of a key? Query 7 lists them.
-- ---------------------------------------------------------------------------------------------
SELECT COALESCE(NULLIF(element_at(resource_tags, 'user_component'), ''), '(untagged)') AS component,
       ROUND(SUM(line_item_unblended_cost), 2) AS cost_usd,
       ROUND(100 * SUM(line_item_unblended_cost) / SUM(SUM(line_item_unblended_cost)) OVER (), 1) AS pct
FROM cur2
WHERE billing_period = '2026-12'
  AND line_item_line_item_type NOT IN ('Credit', 'Refund', 'Tax')
GROUP BY 1
ORDER BY 2 DESC;

-- ---------------------------------------------------------------------------------------------
-- 3. What is untagged? The resources behind query 2's "(untagged)" row, biggest first.
-- ---------------------------------------------------------------------------------------------
SELECT line_item_product_code, line_item_usage_type, line_item_resource_id,
       ROUND(SUM(line_item_unblended_cost), 2) AS cost_usd
FROM cur2
WHERE billing_period = '2026-12'
  AND COALESCE(element_at(resource_tags, 'user_component'), '') = ''
  AND line_item_line_item_type = 'Usage'
GROUP BY 1, 2, 3
ORDER BY 4 DESC
LIMIT 25;

-- ---------------------------------------------------------------------------------------------
-- 4. EKS split cost allocation: pod-level cost per namespace and workload. AWS splits each
--    EC2 node's cost over the pods on it by max(requests, usage), the same idea as the
--    Prometheus model. split_line_item_unused_cost is the node capacity nobody requested.
--    Needs "Split cost allocation data" turned on for EKS in Billing preferences.
-- ---------------------------------------------------------------------------------------------
SELECT element_at(resource_tags, 'aws_eks_namespace')  AS namespace,
       element_at(resource_tags, 'aws_eks_workload_name') AS workload,
       ROUND(SUM(split_line_item_split_cost), 4)  AS split_cost_usd,
       ROUND(SUM(split_line_item_unused_cost), 4) AS unused_cost_usd,
       -- full cost of the workload = its split + its share of the node's unused capacity
       ROUND(SUM(split_line_item_split_cost + split_line_item_unused_cost), 4) AS full_cost_usd
FROM cur2
WHERE billing_period = '2026-12'
  AND COALESCE(split_line_item_parent_resource_id, '') <> ''
GROUP BY 1, 2
ORDER BY 3 DESC;

-- ---------------------------------------------------------------------------------------------
-- 5. Daily cost of the NAT gateway: hours vs bytes processed. If bytes dominate, traffic to
--    ECR/S3 is going through NAT instead of VPC endpoints (week 10 fixes this).
-- ---------------------------------------------------------------------------------------------
SELECT DATE(line_item_usage_start_date) AS day,
       ROUND(SUM(CASE WHEN line_item_usage_type LIKE '%NatGateway-Hours' THEN line_item_unblended_cost END), 3) AS nat_hours_usd,
       ROUND(SUM(CASE WHEN line_item_usage_type LIKE '%NatGateway-Bytes' THEN line_item_unblended_cost END), 3) AS nat_bytes_usd,
       ROUND(SUM(CASE WHEN line_item_usage_type LIKE '%NatGateway-Bytes' THEN line_item_usage_amount END), 2) AS nat_gb
FROM cur2
WHERE billing_period = '2026-12'
  AND line_item_usage_type LIKE '%NatGateway%'
GROUP BY 1
ORDER BY 1;

-- ---------------------------------------------------------------------------------------------
-- 6. Things that cost money while the lab is "down": anything with cost on a day the
--    cluster had no EC2 node hours. Forgotten load balancers, EBS volumes, Elastic IPs.
-- ---------------------------------------------------------------------------------------------
WITH node_days AS (
  SELECT DISTINCT DATE(line_item_usage_start_date) AS day
  FROM cur2
  WHERE billing_period = '2026-12' AND line_item_usage_type LIKE '%BoxUsage%'
)
SELECT DATE(line_item_usage_start_date) AS day, line_item_product_code, line_item_usage_type,
       line_item_resource_id, ROUND(SUM(line_item_unblended_cost), 3) AS cost_usd
FROM cur2
WHERE billing_period = '2026-12'
  AND line_item_line_item_type = 'Usage'
  AND DATE(line_item_usage_start_date) NOT IN (SELECT day FROM node_days)
GROUP BY 1, 2, 3, 4
HAVING SUM(line_item_unblended_cost) > 0.01
ORDER BY 1, 5 DESC;

-- ---------------------------------------------------------------------------------------------
-- 7. Which tag keys does the export actually contain? (Run first when a tag query returns nothing.)
-- ---------------------------------------------------------------------------------------------
SELECT k AS tag_key, COUNT(*) AS line_items
FROM cur2
CROSS JOIN UNNEST(map_keys(resource_tags)) AS t(k)
WHERE billing_period = '2026-12'
GROUP BY 1
ORDER BY 2 DESC;

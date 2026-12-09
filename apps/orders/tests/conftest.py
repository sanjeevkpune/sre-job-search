import os

# Don't build the module-level app (it would create ./orders.db) during tests.
os.environ["ORDERS_SKIP_AUTOCREATE"] = "1"

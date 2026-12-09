"""Seed data for the catalog. Kept in memory: the catalog is read-heavy and
stateless, so any replica can serve any request."""

PRODUCTS = [
    {"id": "p-100", "name": "Mechanical keyboard", "price": 89.00, "stock": 25},
    {"id": "p-101", "name": "USB-C dock", "price": 129.00, "stock": 10},
    {"id": "p-102", "name": "27-inch monitor", "price": 279.00, "stock": 8},
    {"id": "p-103", "name": "Noise-cancelling headphones", "price": 199.00, "stock": 15},
    {"id": "p-104", "name": "Laptop stand", "price": 39.00, "stock": 40},
    {"id": "p-105", "name": "Webcam 4K", "price": 119.00, "stock": 12},
]

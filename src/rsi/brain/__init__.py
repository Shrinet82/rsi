"""The brain: the product's triage suggestions and self-improvement gate, served over HTTP to the Go server.

It holds no files and never opens the database: the server pushes the corpus of reviewed tickets
(product_design.md Draft 3, sections 4, 7 and 8).
"""

CONTRACT = 1  # bumped only when the HTTP contract changes; independent of the server's database schema

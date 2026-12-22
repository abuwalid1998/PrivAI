from prometheus_client import Counter, Histogram

http = Counter("privai_http_requests_total", "HTTP requests", ["method", "status"])
decisions = Counter("privai_decisions_total", "Risk decisions", ["decision"])
ai_jobs = Counter("privai_ai_jobs_total", "AI jobs by final status", ["status"])
ai_latency = Histogram("privai_ai_latency_seconds", "Model answer time", buckets=(1, 2, 5, 10, 30, 60, 120, 300, 600))
detok = Counter("privai_detokenize_total", "Restoration requests", ["outcome"])
pipeline = Histogram("privai_assessment_seconds", "Scan, transform and score time", buckets=(.05, .1, .25, .5, 1, 2, 5, 10, 30, 60))

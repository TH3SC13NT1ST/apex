"""APEX Evolution Engine: the weekly research loop that audits APEX, learns from its mistakes and tests
new ideas against the current champion, under rules that keep the evidence honest.

Modules
    ledger       append-only, hash-chained record store (experiments, mistakes, knowledge, audit log)
    guard        the locked CPI holdout, compute limits and run locks
    scoring      proper scoring rules, calibration, selective prediction, bootstrap tests, multiple testing
    dataset      point-in-time rows for the CPI bracket forecasting problem (dev months and forward)
    models       the model zoo: baselines, calibrators, blends and a Bayesian logistic model
    arena        champion vs challenger evaluation, model registry, promotion requests and rollback
    mistakes     the permanent mistake database and the "learnable pattern or ordinary noise?" test
    knowledge    research memory: findings, papers (with links), datasets, bugs, lessons
    ideas        improvement ideas, generated from evidence and ranked
    diagnostics  self-checks: data integrity, leakage guards, calibration drift, secrets, tests
    report       the weekly improvement report
    cycle        the weekly cycle that ties it together (scheduled, or started from the dashboard)
    approve      the human approval desk: promote, reject, roll back

Nothing here places orders, connects to an account or edits raw data or past results.
"""

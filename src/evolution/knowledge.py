"""Research memory: what APEX knows, where it came from, and what it already tried.

Kinds of entry: paper, dataset, finding, bug, lesson, formula, pattern. Each has a source and, for
papers and datasets, a link. Entries are append-only; an update is a new record with the same id.

Papers have an honest status:
    "summarized"   read and summarized by a person or by Claude while building APEX, with the takeaway
                   and where it is applied
    "retrieved"    found by the weekly search (arXiv's free API), title and abstract stored, NOT yet read.
                   The dashboard counts these separately so "papers reviewed" is never inflated.
"""

import time
import xml.etree.ElementTree as ET
from urllib.parse import quote

from evolution.ledger import Ledger

SEED_PAPERS = [
    ("brier1950", "Verification of forecasts expressed in terms of probability", "G. W. Brier", 1950,
     "https://doi.org/10.1175/1520-0493(1950)078%3C0001:VOFEIT%3E2.0.CO;2",
     "Defines the Brier score, APEX's primary forecast metric.", "evolution/scoring.py"),
    ("murphy1973", "A new vector partition of the probability score", "A. H. Murphy", 1973,
     "https://doi.org/10.1175/1520-0450(1973)012%3C0595:ANVPOT%3E2.0.CO;2",
     "Brier = reliability - resolution + uncertainty: separates calibration from discrimination.",
     "evolution/scoring.py (murphy)"),
    ("gneiting2007", "Strictly Proper Scoring Rules, Prediction, and Estimation", "T. Gneiting, A. E. Raftery", 2007,
     "https://doi.org/10.1198/016214506000001437",
     "Proper scores (Brier, log loss) can't be gamed by misreporting probabilities; use them, not accuracy alone.",
     "evolution/scoring.py"),
    ("zadrozny2002", "Transforming classifier scores into accurate multiclass probability estimates",
     "B. Zadrozny, C. Elkan", 2002, "https://doi.org/10.1145/775047.775151",
     "Isotonic regression as a calibration method.", "models.market_isotonic_v1"),
    ("kull2017", "Beta calibration: a well-founded and easily implemented improvement on logistic calibration for binary classifiers", "M. Kull, T. Silva Filho, P. Flach", 2017,
     "https://proceedings.mlr.press/v54/kull17a.html",
     "Beta calibration fixes asymmetric miscalibration that Platt scaling can't.", "models.market_beta_v1"),
    ("guo2017", "On Calibration of Modern Neural Networks", "C. Guo et al.", 2017, "https://arxiv.org/abs/1706.04599",
     "Bigger, deeper models are often worse calibrated; check calibration before trusting a complex model.",
     "arena deterioration check (ECE)"),
    ("geifman2017", "Selective Classification for Deep Neural Networks", "Y. Geifman, R. El-Yaniv", 2017,
     "https://arxiv.org/abs/1705.08500", "Risk-coverage trade-off: report accuracy together with coverage.",
     "evolution/scoring.py (selective)"),
    ("snowberg2010", "Explaining the Favorite-Long Shot Bias: Is it Risk-Love or Misperceptions?",
     "E. Snowberg, J. Wolfers", 2010, "https://doi.org/10.1086/655844",
     "Longshots tend to be overpriced in betting markets: the hypothesis behind the paper fade strategy.",
     "paper.kalshi_calibrated_fade_v1"),
    ("wolfers2004", "Prediction Markets", "J. Wolfers, E. Zitzewitz", 2004, "https://doi.org/10.1257/0895330041371321",
     "Prediction market prices are usually good probability forecasts: the market is the benchmark to beat.",
     "arena champion = market_mid_v1"),
    ("diebold1995", "Comparing Predictive Accuracy", "F. X. Diebold, R. S. Mariano", 1995,
     "https://doi.org/10.1080/07350015.1995.10524599", "Test loss differences between forecasters, not raw scores.",
     "arena.compare (paired bootstrap of loss differences)"),
    ("white2000", "A Reality Check for Data Snooping", "H. White", 2000, "https://doi.org/10.1111/1468-0262.00152",
     "When many models are tried on the same data, the best one looks good by luck.", "arena Holm correction"),
    ("hansen2005", "A Test for Superior Predictive Ability", "P. R. Hansen", 2005,
     "https://doi.org/10.1198/073500105000000063", "A sharper version of White's reality check.",
     "idea backlog (SPA test)"),
    ("holm1979", "A Simple Sequentially Rejective Multiple Test Procedure", "S. Holm", 1979,
     "https://www.jstor.org/stable/4615733", "Family-wise error control used for each cycle's challengers.",
     "evolution/scoring.py (holm)"),
    ("bh1995", "Controlling the False Discovery Rate", "Y. Benjamini, Y. Hochberg", 1995,
     "https://doi.org/10.1111/j.2517-6161.1995.tb02031.x", "FDR control used for mistake segment tests.",
     "evolution/mistakes.py"),
    ("bailey2014", "The Deflated Sharpe Ratio", "D. H. Bailey, M. Lopez de Prado", 2014,
     "https://doi.org/10.3905/jpm.2014.40.5.094", "Adjusts a Sharpe ratio for the number of strategies tried.",
     "src/metrics.py (dsr)"),
    ("bailey2017", "The Probability of Backtest Overfitting", "D. H. Bailey, J. Borwein, M. Lopez de Prado, Q. J. Zhu",
     2017, "https://doi.org/10.21314/JCF.2016.322", "Backtest selection overfits quickly; keep a true holdout.",
     "guard (locked holdout, forward gate)"),
    ("harvey2016", "...and the Cross-Section of Expected Returns", "C. R. Harvey, Y. Liu, H. Zhu", 2016,
     "https://doi.org/10.1093/rfs/hhv059", "With hundreds of factors tested, t > 3 is a more honest bar than t > 2.",
     "trial counting in the experiment registry"),
    ("angelopoulos2021", "A Gentle Introduction to Conformal Prediction and Distribution-Free Uncertainty Quantification",
     "A. N. Angelopoulos, S. Bates", 2021, "https://arxiv.org/abs/2107.07511",
     "Distribution-free prediction intervals; candidate method for CPI print intervals.", "idea backlog"),
    ("lakshminarayanan2017", "Simple and Scalable Predictive Uncertainty Estimation using Deep Ensembles",
     "B. Lakshminarayanan, A. Pritzel, C. Blundell", 2017, "https://arxiv.org/abs/1612.01474",
     "Ensembles give usable uncertainty estimates.", "idea backlog"),
    ("chen2016", "XGBoost: A Scalable Tree Boosting System", "T. Chen, C. Guestrin", 2016,
     "https://arxiv.org/abs/1603.02754", "Gradient boosting; strong on tabular data once there is enough of it.",
     "idea backlog (blocked until more data)"),
    ("lim2019", "Temporal Fusion Transformers for Interpretable Multi-horizon Time Series Forecasting",
     "B. Lim, S. O. Arik, N. Loeff, T. Pfister", 2019, "https://arxiv.org/abs/1912.09363",
     "Transformer forecaster; needs far more observations than APEX has.", "idea backlog (blocked)"),
    ("hamilton1989", "A New Approach to the Economic Analysis of Nonstationary Time Series and the Business Cycle",
     "J. D. Hamilton", 1989, "https://doi.org/10.2307/1912559", "Markov regime switching.",
     "idea backlog (regime detection)"),
    ("knotek2017", "Nowcasting U.S. Headline and Core Inflation", "E. S. Knotek II, S. Zaman", 2017,
     "https://doi.org/10.1111/jmcb.12401", "The method behind the Cleveland Fed nowcast APEX records daily.",
     "models.nowcast_normal_v1"),
    ("akiba2019", "Optuna: A Next-generation Hyperparameter Optimization Framework", "T. Akiba et al.", 2019,
     "https://arxiv.org/abs/1907.10902", "Hyperparameter search; only safe inside nested walk-forward validation.",
     "idea backlog"),
]

SEED_DATASETS = [
    ("kalshi_public", "Kalshi public market data API", "https://docs.kalshi.com",
     "In use. Free, no key for market data. Point-in-time via our own daily recordings.", "in use"),
    ("cleveland_nowcast", "Cleveland Fed inflation nowcast", "https://www.clevelandfed.org/indicators-and-data/inflation-nowcasting",
     "In use. Public. Vintages only from our own daily recordings (the site shows the latest).", "in use"),
    ("yahoo_etf", "Yahoo Finance adjusted ETF closes (yfinance)", "https://finance.yahoo.com",
     "In use for ETF research. Unofficial access; terms limit redistribution. Adjusted closes get restated.", "in use"),
    ("alfred", "ALFRED: archival FRED vintages (St. Louis Fed)", "https://alfred.stlouisfed.org",
     "True point-in-time macro data (what was known on each date). API needs a free key: account creation "
     "needs Collin's approval.", "candidate"),
    ("bls_api", "BLS Public Data API", "https://www.bls.gov/developers/",
     "Official CPI, payrolls, unemployment. v1 works without a key (low limits); v2 needs free registration.",
     "candidate"),
    ("treasury_yields", "U.S. Treasury daily par yield curve", "https://home.treasury.gov/policy-issues/financing-the-government/interest-rate-statistics",
     "Public CSV. Breakeven inflation (nominal vs TIPS) is a market-implied inflation signal.", "candidate"),
    ("kalshi_other_archives", "Kalshi historical archives for payrolls, unemployment, Fed markets",
     "https://docs.kalshi.com",
     "Same free API as CPI; would add independent forecasting problems (more observations).", "candidate"),
    ("news_sentiment", "Financial news sentiment", "",
     "Most good sources are paid or restrict use. Needs licensing review and Collin's approval before any spend.",
     "blocked: licensing/cost"),
]

SEED_FINDINGS = [
    ("f_kalshi_calibrated", "finding", "Kalshi CPI prices are well calibrated",
     "Brier about 0.07 at T-24h and T-1h vs about 0.18-0.20 for naive CPI baselines (docs/research_log.md)."),
    ("f_no_rule_profit", "finding", "No simple rule beat Kalshi after fees",
     "avg12-disagreement and longshot-fade rules: no evidence of profit after Kalshi taker fees (Step 3)."),
    ("f_nowcast_g3", "finding", "Cleveland Fed nowcast did not beat Kalshi (gate G3 no-go)",
     "Higher Brier than the market on development months; its trades lost about 2c/contract, CI includes zero."),
    ("f_etf_trend", "finding", "ETF trend following cut drawdowns but not risk-adjusted return significantly",
     "Max drawdown -10% vs SPY -51% since 2007; Sharpe differences vs benchmarks not significant (G2)."),
    ("b_25oct", "bug", "KXCPI-25OCT settled although BLS published no October 2025 CPI",
     "Unverified settlement; excluded from baselines and flagged in the mistake database as a data-quality issue."),
    ("l_market_is_bar", "lesson", "The market is the bar",
     "Every model so far lost to the market price. A challenger must beat it on the same rows, after a "
     "multiple-testing correction, and then again on data recorded after it was frozen."),
    ("l_complexity", "lesson", "Complexity has to pay for itself",
     "With about 30 development months, models with many parameters overfit easily; compare complexity "
     "against walk-forward gain, not in-sample fit."),
]

FORMULAS = [
    ("formula_brier", "Brier score", "BS = mean((p - y)^2); lower is better; 0.25 = always saying 50%."),
    ("formula_logloss", "Log loss", "LL = -mean(y ln p + (1 - y) ln(1 - p)); punishes confident misses hard."),
    ("formula_ece", "Expected calibration error", "ECE = sum_b (n_b / n) |mean_p_b - freq_b| over probability bins."),
    ("formula_fee", "Kalshi taker fee", "fee = ceil_to_cent(0.07 * C * P * (1 - P)) for C contracts at price P."),
    ("formula_holm", "Holm correction", "Sort p-values; reject p_(k) while p_(k) <= alpha / (m - k + 1)."),
    ("formula_pbinom", "Calibration z-test", "z = (hits - sum p) / sqrt(sum p(1 - p)) for a segment of forecasts."),
]

ARXIV_QUERIES = [
    'all:"prediction market" AND all:forecast',
    'all:"probability calibration" AND all:forecasting',
    'all:"inflation" AND all:nowcasting',
    'all:"forecast combination"',
    'all:"conformal prediction" AND all:"time series"',
    'all:"selective prediction" OR all:"learning to abstain"',
]


def seed(led: Ledger) -> int:
    """Write the starting knowledge once (ids make it idempotent)."""
    n = 0
    for pid, title, authors, year, link, takeaway, applied in SEED_PAPERS:
        n += bool(led.append_once("knowledge", {"id": f"paper:{pid}", "kind": "paper", "title": title,
                                                "authors": authors, "year": year, "link": link, "summary": takeaway,
                                                "applied_in": applied, "status": "summarized",
                                                "source": "APEX build team (setup)"}, "id"))
    for did, title, link, note, status in SEED_DATASETS:
        n += bool(led.append_once("knowledge", {"id": f"dataset:{did}", "kind": "dataset", "title": title,
                                                "link": link, "summary": note, "status": status,
                                                "source": "APEX build team (setup)"}, "id"))
    for fid, kind, title, text in SEED_FINDINGS:
        n += bool(led.append_once("knowledge", {"id": f"{kind}:{fid}", "kind": kind, "title": title, "summary": text,
                                                "status": "recorded", "source": "docs/research_log.md, docs/decisions.md"},
                                  "id"))
    for fid, title, text in FORMULAS:
        n += bool(led.append_once("knowledge", {"id": f"formula:{fid}", "kind": "formula", "title": title,
                                                "summary": text, "status": "recorded", "source": "APEX code"}, "id"))
    return n


def parse_arxiv(xml_text: str) -> list[dict]:
    ns = {"a": "http://www.w3.org/2005/Atom"}
    root = ET.fromstring(xml_text)
    out = []
    for e in root.findall("a:entry", ns):
        aid = (e.findtext("a:id", default="", namespaces=ns) or "").strip()
        out.append({"arxiv_id": aid.rsplit("/", 1)[-1], "link": aid,
                    "title": " ".join((e.findtext("a:title", default="", namespaces=ns) or "").split()),
                    "summary": " ".join((e.findtext("a:summary", default="", namespaces=ns) or "").split())[:900],
                    "published": e.findtext("a:published", default="", namespaces=ns),
                    "authors": ", ".join(a.findtext("a:name", default="", namespaces=ns)
                                         for a in e.findall("a:author", ns))[:300]})
    return out


def search_papers(led: Ledger, max_requests: int, gap_s: float, per_query: int = 5, http_get=None) -> dict:
    """Ask arXiv (free, no key) for the newest papers on APEX's topics; store new ones as 'retrieved'.

    Polite by design: at most `max_requests` queries, `gap_s` seconds apart, one slow retry when arXiv
    says it is busy (429/503), and it stops after two failures in a row instead of hammering the API."""
    if http_get is None:
        import requests

        def http_get(url):
            for attempt in range(2):
                r = requests.get(url, timeout=45, headers={"User-Agent": "apex-research/1.0 (weekly literature check)"})
                if r.status_code in (429, 503) and attempt == 0:
                    time.sleep(max(gap_s * 3, 15))
                    continue
                r.raise_for_status()
                return r.text
            r.raise_for_status()
            return r.text
    found, new, errors, streak = 0, 0, [], 0
    for i, q in enumerate(ARXIV_QUERIES[:max_requests]):
        if streak >= 2:
            errors.append("stopped early after two failures in a row (arXiv busy or offline)")
            break
        if i:
            time.sleep(gap_s)
        url = (f"https://export.arxiv.org/api/query?search_query={quote(q)}&sortBy=submittedDate"
               f"&sortOrder=descending&max_results={per_query}")
        try:
            entries = parse_arxiv(http_get(url))
            streak = 0
        except Exception as e:  # noqa: BLE001 - offline or rate-limited: note it and carry on
            code = getattr(getattr(e, "response", None), "status_code", None)
            errors.append(f"{q}: {type(e).__name__}{f' {code}' if code else ''}")
            streak += 1
            continue
        for p in entries:
            found += 1
            if led.append_once("knowledge", {"id": f"paper:arxiv:{p['arxiv_id']}", "kind": "paper",
                                             "title": p["title"], "authors": p["authors"], "link": p["link"],
                                             "published": p["published"], "abstract": p["summary"], "query": q,
                                             "status": "retrieved", "source": "arXiv API (weekly search)"}, "id"):
                new += 1
    return {"found": found, "new": new, "errors": errors}


def remember(led: Ledger, kind: str, key: str, title: str, summary: str, source: str, **extra) -> dict | None:
    return led.append_once("knowledge", {"id": f"{kind}:{key}", "kind": kind, "title": title, "summary": summary,
                                         "status": "recorded", "source": source, **extra}, "id")


def stats(led: Ledger) -> dict:
    items = list(led.latest("knowledge").values())
    kinds = {}
    for k in items:
        kinds[k["kind"]] = kinds.get(k["kind"], 0) + 1
    papers = [k for k in items if k["kind"] == "paper"]
    return {"total": len(items), "by_kind": kinds,
            "papers_summarized": sum(1 for p in papers if p.get("status") == "summarized"),
            "papers_retrieved_unread": sum(1 for p in papers if p.get("status") == "retrieved")}

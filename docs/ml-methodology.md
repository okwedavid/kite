# ML and quantitative methodology

## Model card: advisory text classifier

| Item | Specification |
| --- | --- |
| Model | Word unigram/bigram TF–IDF (up to 30,000 features) → L2-regularized logistic regression. See [`ml.py`](../backend/app/ml.py#L26). |
| Input/output | Trained on `text,category` with optional shared `group_id`. At inference, signal title and description → advisory top class or `unknown`. Missing lane-specific model, no vocabulary overlap or score below the configured 0.60 threshold causes abstention; probabilities are uncalibrated. |
| Labels | `mobility`, `safety`, `health`, `services`, `logistics`, `other`; CSV may include a subset, minimum two. `other` is a learned class, not an out-of-distribution detector. |
| Intended use | Evidence for a human reviewing topic categorization, not label mutation, verification, prioritization for emergency response, or inference about people. Probabilities are uncalibrated and do not express how likely a reported event is to be true. |
| Data | Synthetic demo: 48 authored phrases (8/class). Live lane: operator-provided labeled CSV, not a bundled validated corpus. No automatic training from reports or provider tags. |
| Evaluation and lineage | A seeded stratified group four-fold holdout approximates a 75/25 split. Shared incident IDs and normalized token duplicates are linked into groups. Reports include accuracy, macro F1, per-class metrics, confusion matrix, group overlap, abstention coverage, selective accuracy, and a dataset fingerprint. SQLite keeps the latest evaluation by lane and points to its trusted Joblib artifact. |
| Known weaknesses | Tiny fixture set, annotation ambiguity, lexical drift, spelling and multilingual variation, lagged and imbalanced source coverage. Grouping cannot resolve paraphrases or publisher/event overlap unless group linkage is known, and does not control temporal/geographic shift. |

With training corpus size $N$, document frequency $df_t$ and term count $c_{dt}$, Scikit-learn's baseline uses smoothed $idf_t=1+\log((1+N)/(1+df_t))$ and unit-L2-normalized vectors from $v_{dt}=c_{dt}idf_t$. Both vocabulary and IDF are fit on training text only. Normalize case/whitespace before splitting, reject exact texts with conflicting labels, and remove exact duplicates. Training requires five distinct texts per included class; CSV limits are 25 MB and 20,000 rows, with text length 2–4,000 after normalization.

For multiple classes, $z_k=w_k^\top x+b_k$ and $p_k=e^{z_k}/\sum_j e^{z_j}$; binary uses a sigmoid and its complement. Fit by minimizing log loss with L2 penalty on weights. Report $\mathrm{accuracy}=\sum_k C_{kk}/n$ and $\mathrm{macroF1}=K^{-1}\sum_k 2TP_k/(2TP_k+FP_k+FN_k)$ with zero for undefined terms. In $C$, rows are actual labels and columns predicted labels in the reported order.

## Spatial and anomaly analytics

- **DBSCAN** ([`analytics.py`](../backend/app/analytics.py#L55)): for located non-weather records, compute Haversine distance $h$ in km on a sphere of radius 6371.0088 km. For latitude $\phi$, longitude $\lambda$ in radians, $h=2R\arcsin(\sqrt{\sin^2(\Delta\phi/2)+\cos\phi_1\cos\phi_2\sin^2(\Delta\lambda/2)})$. Within a lane, composite $D=\sqrt{(h/2.5)^2+(\Delta t/36\,\mathrm{h})^2+(1.25\,\mathbf 1_{\mathrm{different\ category}})^2}$. Use `eps=1`, `min_samples=3` including self, and omit noise. The API takes up to 1,000 recent signals per lane over 48 h; input caps can omit eligible observations. Dense pairwise computation is quadratic. Density chaining means a cluster's diameter can exceed 2.5 km. Center is mean latitude plus circular mean longitude, not a verified site or polygon.
- **Volume anomaly** ([`analytics.py`](../backend/app/analytics.py#L108)): floor the reference time to a UTC hour and use non-overlapping rolling 24 h bins from that boundary (left-inclusive/right-exclusive), separately by exact category, location label and lane. Exclude weather. Compare latest completed bin $x$ with up to 30 prior populated bins $H$; ignore empty bins as unknown coverage. Require $x>0$, $|H|\ge14$ and at least two distinct historical counts. Fit one-dimensional Isolation Forest on $H$ (64 trees, seed 42, contamination 0.15); flag when $x>\bar H$ and (`decision_function(x) < 0` or $x>\max H$). Score is the offset-adjusted sklearn decision value (lower is more unusual), not a probability. A capped cohort is not evaluated in the baseline endpoint. This detects reporting-volume changes, including feed/outlet changes, not incident surges.
- **Illustrative scenario index** ([`analytics.py`](../backend/app/analytics.py#L330)): $100[0.30\min(v/50,1)+0.25\min(r/50,1)+0.30(1-a)+0.15c]$, with count $v$, mm $r$, assumed road availability fraction $a$, and dominant category share $c$. Baseline uses bounded nearby located non-demo signals in 24 h, excludes weather from the count, uses the latest nearby model interval (assumes zero when missing), and assumes $a=1$. Return scenario minus baseline index after index rounding. Weights are illustrative, not learned or calibrated. The upgrade separately lists mapped facilities inside the user radius and attaches at most five baseline signal IDs within 1 km of each live facility; counts derive from the bounded baseline sample. It reports synthetic facilities separately and caps the displayed facility list at 25. This proximity context does not change either index or estimate physical risk, population exposure, travel time or operating status.

## Reproduction

From `backend/` in PowerShell, in a fresh shell with no production DB configured:

```powershell
uv sync --locked --python 3.12
$env:KITE_DATABASE_URL = 'sqlite:///:memory:'
$env:KITE_DEMO = 'true'
$artifacts = Join-Path ([System.IO.Path]::GetTempPath()) ('kite-ml-' + [guid]::NewGuid().ToString())
uv run --locked python -m app.ml experiment --demo --artifacts $artifacts
uv run --locked pytest -q tests/test_ml_analytics.py
```

Final synthetic run: 36 train / 12 test; zero group overlap; raw argmax accuracy 6/12 (50%); macro F1 0.4444; 0/12 accepted at the 0.60 threshold (selective accuracy undefined); seed 42; fingerprint `783cf41d6e049f9bcd5cc33466e1fcea6f000549d501ef5327aeceee019fe74a`. These are fixture results only, and the threshold deliberately abstained from all test predictions. The in-memory DB disappears after the command; use a new dedicated file-backed SQLite DB and the same environment/artifact filesystem if inspecting the result via `/api/v1/models/evaluation`. Re-run with locked versions and compare metrics/fingerprint, not timestamps or random artifact names. Keep or remove the temp artifacts according to local test policy. For a licensed, reviewed CSV, use `uv run --locked python -m app.ml train --csv .\labeled.csv --artifacts $artifacts` against a separate experiment DB. Never load untrusted Joblib files.

## Ground truth and validation gate

Synthetic labels only test plumbing and method behavior. Headline matches, discovery dates, community review decisions and provider tags do not establish actual incident time, location, truth or complete coverage; OSM is not operational availability and Open-Meteo is not a gauge. Do not use them as independent labels without adjudication. Before making live performance claims: define a label guide; obtain permission and de-identify; collect local, multilingual examples; have independent reviewers resolve disagreements and report agreement; split by incident/source and forward time; compare a simple baseline, per-class metrics and confidence intervals by cohort; evaluate coverage and abstention, and calibrate separately if probabilities will be shown to users. For anomaly validation, log feed outages/caps and compare against independently verified event timelines and normal periods; report false alerts, detection delays and missing-coverage rates. No such field evaluation is claimed.

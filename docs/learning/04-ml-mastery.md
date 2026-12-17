# 04 — ML mastery: text, ranking, grouping, and evaluation

The calculations below use invented data. They teach pandas/sklearn concepts, not verified choices of vectorizers, estimators, hyperparameters, or metrics in KITE. Trace the actual pipeline in chapter 02 before presenting any specific algorithm as shipped.

## Frame the target before fitting

A category classifier predicts labels like `mobility` or `services`; clustering groups similar records without needing those labels; anomaly detection ranks deviations from a reference population. These are distinct tasks. Define the unit (post, deduplicated record, cluster, or time bucket), reference time, and intended action. An unresolved place may still be useful for text classification but is not eligible for precise geographic analysis.

In pandas, prefer explicit column types and `isna()` checks. Read identifiers as strings if leading zeroes matter; parse timestamps intentionally. Decide whether a failed parse becomes quarantined, excluded, or a missing feature. Joins can multiply rows: if two observations and three mirrors share a key, a many-to-many merge emits six rows. Use cardinality checks and compare row counts and unique IDs before/after. Fit learned preprocessing on training data only; transform validation/test using the fitted objects, ideally as part of a pipeline.

## TF–IDF and cosine similarity

With smoothing and natural logarithms, `idf(t) = ln((1 + N)/(1 + df(t))) + 1`; a raw-count weighting is `w(t,d) = tf(t,d) × idf(t)`. Vocabulary `[bridge, bus, clinic]`, documents `bridge bus`, `bridge`, `clinic bus`. Here `N=3`, `df=(2,2,1)` gives `idf≈(1.288,1.288,1.693)`. Vectors are approximately `(1.288,1.288,0)`, `(1.288,0,0)`, `(0,1.288,1.693)`.

Cosine is `x·y/(||x||₂ ||y||₂)`. For documents 1 and 2, it is `1/√2≈0.707`; for 1 and 3 it is about `0.428`; 2 and 3 share no terms and score zero. L2-normalized vectors permit comparison by dot product. Empty documents or unseen-only vocabulary can cause zero vectors; decide what “no lexical evidence” means rather than forcing a numerical match. Synonyms, negation, local spellings, and boilerplate can make lexical similarity a poor proxy for event identity.

## Decisions and thresholds

A binary model with score `z = b + w·x` can map it to `p = 1/(1+exp(-z))`. For `b=-1`, one feature `x=2`, `w=1`, `z=1` and `p≈0.731`. A threshold of 0.7 predicts positive; 0.8 predicts negative. A score resembling a probability is not evidence that the model is calibrated on current inputs. If thresholds are tuned on the test set, reported performance is optimistic. For multiple categories, compare per-class counts and inspect common confusions before relying on one aggregate.

For a positive class with `TP=18, FP=6, FN=12, TN=64`: precision `TP/(TP+FP)=0.75`, recall `TP/(TP+FN)=0.60`, F1 `2PR/(P+R)≈0.667`, accuracy `(TP+TN)/100=0.82`. The always-negative baseline scores 70% accuracy with zero positive recall. Macro-F1 weights classes equally; weighted F1 weights by support. In a single-label multiclass task, micro-F1 typically equals accuracy; it can hide rare-class failures. Report class support and which data split the metrics describe.

## Grouping and anomalies

With a distance threshold of `0.3`, pair distances `d(A,B)=0.2`, `d(B,C)=0.2`, `d(A,C)=0.4` form one connected component if edges below threshold are joined transitively. That does not imply A and C are directly similar. Inspect overlap in time/place and cap or flag chains. Exact duplicates should be distinct from related observations, and neither similarity nor a cluster ID establishes truth.

For a toy count baseline with mean `μ=10` and standard deviation `σ=2`, a bucket with `x=16` has `z=(x−μ)/σ=3`. If the baseline is constant (`σ=0`), z is undefined; choose an explicit policy instead of inventing a strong score. Widespread provider retries or duplicated reposts can induce a spike even if underlying activity is unchanged. Compare by collection coverage and relevant time pattern; treat `no feed` differently from `0 observed`.

## Apply this to the current code

`backend/app/ml.py:72` uses trusted labeled CSV (`text,category`, optional `group_id`) or the 48 marked phrases in `backend/app/synthetic_training.csv`. `linked_groups` joins equivalent normalized token sequences or supplied group IDs transitively. `grouped_holdout` tries seeded `StratifiedGroupKFold` with four folds and picks a valid test fold closest to a quarter per class, requiring every label in train and test. It hashes the canonical grouped rows and fits unigram/bigram TF-IDF plus Logistic Regression on train only. Grouping is not general paraphrase detection or a time-forward split; represent mirror families deliberately.

`backend/app/ml.py:208` abstains with `unknown` (not category `other`) when model/vocabulary is missing or the top probability is below threshold. For 12 held-out examples with 3 accepted and 2 accepted correct, coverage is `3/12=25%` and selective accuracy `2/3≈66.7%`; neither is raw argmax accuracy on all 12. Zero acceptance gives null selective accuracy, not zero accuracy. The default threshold is 0.60; this is not a calibrated estimate of event truth, and classification does not change the signal category or verification. Synthetic metrics check the pipeline, not Port Harcourt accuracy; CSV labels are user-supplied and not independently validated.

`backend/app/analytics.py:55` excludes weather and uses precomputed DBSCAN with `eps=1`, `min_samples=3`. Distance is `sqrt((km/2.5)^2 + (hours/36)^2 + penalty^2)` with category penalty 1.25 and fixed distance 10 for mixed lanes. Same-category same-lane samples 1.5 km and 18 h apart yield `sqrt(0.6²+0.5²)≈0.781`, within one neighborhood; one more neighbor is needed for that point to be core. Distinct categories lie outside the neighborhood even at zero spatial/time difference. Chaining can join distant endpoints.

`analytics.py:108` fits seeded Isolation Forest to positive historical 24-hour counts, requires at least 14 varying windows, and emits a positive finding only for above-mean current count with negative decision score or current count above historical maximum. With eligible history mean 10/max 14, current count 15 passes the maximum arm regardless of score. It is not the toy z-score. Positive results are stored; an empty window is not evidence of zero activity.

## Evaluation protocol

1. Freeze a dated labeled slice and the labeling rubric. Record data coverage and annotator ambiguity.
2. Keep duplicate families together across splits. Use forward-in-time evaluation for future performance when chronology matters; if a duplicate family spans the cutoff, define an explicit holdout/purge policy to avoid leakage.
3. Run a simple baseline. Fit feature extraction and models using training only; use validation to choose features, settings and thresholds. Use a held-out test once the policy is fixed.
4. Report sample size, per-class errors, threshold, known missing domains, and matching snapshot/version. If labels are sparse, treat conclusions as provisional. Do not report raw numbers from this chapter as project metrics.
5. Monitor input volume, mix, missingness, and precision where follow-up labels exist. Changing counts can indicate collection drift, not concept drift. Keep outputs at decision-support level.

**Checkpoint:** Recompute the cosine values and F1 by hand, then explain the difference between a classification error, a misleading cluster, and an anomaly due to an ingestion change.

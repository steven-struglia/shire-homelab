# ResNet/CNN Prediction of Sharpe Ratio from Generated Images of the Market

**Source:** Smith Investment Fund, notebook `ResNet_Classifier_Augmentation`, dated January 25, 2022. Converted from [the supplied PDF](../../.orca/drops/resnet%20copy.pdf). Page references below use the 14-page PDF's numbering, not the notebook's printed page numbers. The PDF is a notebook export embedded in a web printout; this README preserves the experiment, key code, and reported results, rather than transcribing site navigation or plotting boilerplate.

## At a glance

- **Question:** Can images of cross-ticker similarity in one 10-trading-day window help predict the market regime of the next window?
- **Input:** Five feature-density maps from daily percentage changes in close, volume, high, open, and low. The maps encode where tickers land in a 2D embedding, not candlesticks or a ticker-by-ticker correlation matrix.
- **Target:** `rally`, `neutral`, or `stressed`, derived from the next window's equal-weight close-return Sharpe proxy. The shown model is a **classifier**, not a continuous Sharpe-ratio regressor.
- **Model actually reported:** AutoKeras chose a **vanilla CNN**, despite the notebook's ResNet title.
- **Result:** 100% final training accuracy, 62.16% internal tuning validation accuracy, and 39.23% accuracy on a shuffled holdout. The large gap is consistent with overfitting. The shuffle and synthetic-data setup do not establish forward performance on real market data.

## 1. Data retrieval and checks (PDF pp. 3–4)

- The source requests US-equity-style OHLCV fields (`open`, `high`, `low`, `close`, `volume`) through `sifinfra.sif_utils.get_equity_data`, from `2000-01-01` to `2020-01-01` as supplied date bounds. It sorts the tickers returned by `get_universe_tickers(100, start, end)`. `100` is a function argument whose meaning is not documented here; the returned close table has 267 ticker columns in the quality check.
- The example calculates `data['close'][1:50].pct_change(1)`, drops the first row, excludes datetime columns, and casts to float. It prints shape `(48, 267)` and displays five rows starting `2000-01-05`, including missing values for some tickers. That shape is a diagnostic slice, not the size of the full dataset.
- The private data helper emits deprecation warnings pointing to `siftools.data_utils`. The PDF does not supply the underlying data, universe selection rules, or exact library versions.

## 2. Turn ticker series into density images (PDF pp. 2, 4–6)

For one attribute, the transform takes a table of time rows and ticker columns. t-SNE embeds the **ticker features** in two dimensions: it builds affinities from distances in the input space, then minimizes KL divergence against the affinities in the embedding. The notebook describes fitting the embedded positions to an image grid using a convex-hull step. The code calls `feature_density_matrix()` to represent how many features map to pixel locations; it does not call a per-observation value-image transform.

Core code from the notebook (layout cleaned up):

```python
def image_transform(X):
    X = X.replace([-np.inf, np.inf], np.nan)
    X = X.fillna(0)
    tsne = TSNE(
        n_components=2, metric='cosine', perplexity=15,
        random_state=1701, n_jobs=-1,
    )
    it = ImageTransformer(
        feature_extractor=tsne, pixels=X.shape[1],
        random_state=1701, n_jobs=-1,
    )
    _ = it.fit(X)
    return it.feature_density_matrix()
```

`TSNE` is from scikit-learn, and `ImageTransformer` is from `pyDeepInsight`. Each call fits a new layout. The square grid size is the number of input ticker columns. In the exploratory plot cell, the code computes percentage changes and slices the first 128 columns into `daily_change`, but the actual transform call uses **`data[x]`**, not that slice. It prints five `267 × 267` maps, then uses `np.dstack` for a `267 × 267 × 5` demonstration array. The resulting figure shows three marginal projections of that cube, summed by default. This is not the layout or input used by the training-data cell.

## 3. Build the window dataset (PDF pp. 7–9)

### Daily changes and Gaussian-copula augmentation

1. For each attribute, an initial diagnostic computes `pct_change(1)`, drops the first row, and filters columns with exactly one unique value. The check for `open` returns `True` (no such columns remain in that intermediate table).
2. The augmentation cell then drops columns with missing values from each raw attribute table (`dropna(axis=1)`), reinitializes `daily_change`, and recomputes percentage changes with the first row removed. The earlier constant-column filter is **not** reapplied in the visible recomputation.
3. Fit a separate `Gaussian(3)` per attribute on `daily_change[v].tail(500)`. Call `g.sample(1000, 'AAPL', 3)` and append the returned table to the corresponding historical changes with `pd.concat`. The prose identifies the generator as a Gaussian copula; the PDF does not show the `Gaussian` implementation or explain the two `3` arguments or the role of `AAPL`. The shown fits took roughly 112–144 seconds each, and sampling took roughly 21–100 seconds each, on unspecified hardware.

### Non-overlapping windows and labels

1. Slice each combined attribute table at offsets `0, 10, 20, ...` using `[i:i+10]`. The source prose describes `10 × 128` chunks (days × tickers), but this cell does **not** explicitly select 128 ticker columns; the actual post-filter column count is not printed. A short final slice is not explicitly dropped here. The author describes the 10-day choice as a compromise between retaining information per window and retaining enough training examples.
2. Zip the five lists of slices and call `image_transform` separately on each attribute of each window, in **close, volume, high, open, low** order. `np.asarray(fdm_train)` creates a channel-first array `(5, H, W)` when the maps have matching dimensions. The PDF does not show a conversion to channel-last before fitting AutoKeras; verify shape and dtype if reproducing.
3. For a close-return window with `p` ticker columns, compute the daily equal-weight series by multiplying each column by `1/p` and summing across columns. The stored `sharpe` is `daily.mean() / daily.std()` (pandas sample standard deviation by default), with no risk-free rate subtraction and no annualization. The notebook computes a separate `sqrt(window_rows)`-scaled value but **does not append it**.
4. Zip the images and stored scores into a DataFrame with columns `img` and `sharpe`. Reported shape: `(603, 2)` before shifting. The first five displayed scores are `0.209404`, `-0.185305`, `0.062001`, `0.062774`, and `0.098683`.

| Class | Rule on stored Sharpe proxy `s` |
| --- | --- |
| `rally` | `s > 0.25` |
| `stressed` | `s < -0.10` |
| `neutral` | Otherwise (including both cutoffs for finite scores) |

The plotted pre-shift class counts show `neutral` as the largest class, then `rally`, then `stressed`. The PDF does not print exact counts for the test split.

## 4. Forecast alignment and AutoKeras (PDF pp. 9–11)

The author first tried predicting the **same** window's regime and described that as successful, without giving a comparable metric. The run shown below predicts the **next** window's regime. It pairs image `i` with label `i+1` and drops the final row to avoid wrapping back to the first label. It then shuffles the pairs and takes a random 30% test split, with no split seed or stratification argument shown.

```python
labels = [
    'rally' if s > 0.25 else 'stressed' if s < -0.1 else 'neutral'
    for s in train_set['sharpe']
]
X = np.asarray(fdms)[:-1]
y = np.asarray(np.roll(labels, -1))[:-1]

shuffle = pd.DataFrame(list(zip(X, y)), columns=['img', 'regime'])
shuffle = shuffle.sample(frac=1)
X = np.asarray(shuffle['img'])
y = np.asarray(shuffle['regime'])
X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.3)

reg = ak.ImageClassifier(max_trials=1, objective='val_accuracy', overwrite=True)
history = reg.fit(X_train, y_train)
```

The one trial took 27 seconds as logged. The training log shows 15 epochs. The tuner summary reports:

| Setting | Reported value |
| --- | --- |
| Image block | `vanilla` (not ResNet) |
| Image normalization / AutoKeras image augmentation | On / off |
| Convolution | One block, two layers, kernel size 3, 32 then 64 filters |
| Max pooling / separable convolution | On / off |
| Convolution-block dropout | `0.25` |
| Classification head | Flatten, dropout `0.5` |
| Optimizer / learning rate | Adam / `0.001` |

AutoKeras image augmentation being off does not mean the experiment used no augmentation: the Gaussian-copula augmentation happened earlier at the tabular-data stage. The log records saved assets under `./image_classifier/best_model/assets`.

## 5. Results and source conclusions (PDF pp. 10–13)

| Metric | Reported value | Meaning |
| --- | ---: | --- |
| Final training accuracy | `1.0000` | Epoch 15; not a test result |
| Minimum training loss | `0.03204503282904625` | Minimum of `history.history['loss']`; the plot falls from about `2.1072` to `0.0320` |
| Tuner validation accuracy | `0.6216216087341309` | Internal `val_accuracy` of the single AutoKeras trial |
| Shuffled holdout accuracy | `0.39226519337016574` | `accuracy_score` on string-cast test labels and flattened predictions |

The author attributes the weak held-out result to poor generalization and/or a shortage of data, and reports that synthetic augmentation and limiting hyperparameter search helped. The PDF does not show a baseline score, an unaugmented control, or a comparable run with a larger search budget, so those improvements cannot be quantified from the supplied evidence. Portfolio clustering and allocation are proposed follow-up applications, not completed experiments.

## 6. Interpretation and replication notes (added during conversion)

- **Next-window labels do not make this a chronological test.** Random splitting can put neighboring pairs on opposite sides of the split, with the same window supplying a label in one pair and an image in the other. The Gaussian generator was fitted and its output appended before splitting; the shown code does not constrain the test set to real data. Appending before chunking and shifting also permits a boundary window or pair to mix or link real and synthetic segments.
- **Independent embeddings can move across windows and channels.** A common seed does not guarantee that the same pixel carries the same meaning in independently fitted t-SNE maps. The experiment tests patterns in feature density, not stable ticker locations. Check the behavior before assuming pixel-level alignment.
- **For a fair rerun, verify shape, time order, and provenance first.** Use chronological splits on real windows with no shared input/target windows across splits; fit any data-dependent filters, shared preprocessing, and augmentation on training history only. Keep validation and test real-only. Compare majority-class and previous-regime baselines on the same splits before testing synthetic augmentation or larger models.
- **Not a runnable reproduction.** The PDF omits the original equity tables, `Gaussian` source, and pinned dependencies, and does not fully specify data or tensor handling. The code excerpts document the visible notebook, not proposed fixes.

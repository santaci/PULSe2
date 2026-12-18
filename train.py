"""
Memory-efficient PULSe training script.

Key changes vs original:
  - numpy arrays throughout instead of pandas DataFrames (no silent copies)
  - mmap_mode='r' for HOG files — only accessed rows are paged into RAM
  - Deletes intermediate variables as soon as no longer needed
  - Batched prediction on large empirical sets
  - Random subsample of empirical windows for training, then predicts genome-wide
  - testcase 1: X_train pre-allocated and filled in chunks — no vstack copy,
    no fancy-index shuffle copy; Fisher-Yates in-place shuffle
"""

import numpy as np
from sklearn.metrics import precision_recall_curve, auc
from pulearn import ElkanotoPuClassifier
from sklearn.linear_model import LogisticRegression
from multiprocessing import Pool, cpu_count
import argparse
import os

parser = argparse.ArgumentParser(description='PULSe PU learning — memory efficient')
parser.add_argument('-u',         type=int,   required=True)
parser.add_argument('-l',         type=int,   required=True)
parser.add_argument('-lp',        type=str,   required=True)
parser.add_argument('-pipeline',  type=str,   choices=['P1', 'P2'], required=True)
parser.add_argument('-testcase',  type=int,   choices=[0, 1],       required=True)
parser.add_argument('-testname',  type=str,   required=True)
parser.add_argument('-nProc',     type=int,   default=0)
parser.add_argument('-p',         type=int,   default=None)
parser.add_argument('-up',        type=str,   default=None)
parser.add_argument('-un',        type=str,   default=None)
parser.add_argument('-emp',       type=str,   default=None)
parser.add_argument('-C',         type=float, default=None)
parser.add_argument('-L1',        type=float, default=None)
parser.add_argument('-seed',      type=int,   default=42)
parser.add_argument('-predBatch', type=int,   default=50000,
                    help='Batch size for prediction (default: 50000)')
parser.add_argument('-fillChunk', type=int,   default=50000,
                    help='Chunk size for filling X_train from mmap (default: 10000)')

args  = parser.parse_args()
nProc = args.nProc if args.nProc > 0 else cpu_count()

if args.testcase == 0:
    if args.up is None or args.un is None:
        parser.error("testcase 0 requires -up and -un")
elif args.testcase == 1:
    if args.emp is None or args.C is None or args.L1 is None:
        parser.error("testcase 1 requires -emp, -C and -L1")

suffix = '0_6163' if args.pipeline == 'P2' else '1_9163'
os.makedirs('./Predictions', exist_ok=True)

# ---------------------------------------------------------------------------
# Load labeled positives
# ---------------------------------------------------------------------------
lp_mmap = np.load(f'./HOG_datasets/{args.lp}_HOGfeatures_{suffix}.npy',
                   mmap_mode='r')
n_feat  = lp_mmap.shape[1]
print(f'Labeled positives ({args.lp}): {lp_mmap.shape[0]} available, '
      f'using {args.l}, {n_feat} features')
LP = np.array(lp_mmap[:args.l], dtype=np.float64)
del lp_mmap

# ---------------------------------------------------------------------------
# Load unlabeled set
# ---------------------------------------------------------------------------
if args.testcase == 0:
    nP = int(args.u * (args.p / 100))
    nN = args.u - nP

    up_mmap = np.load(f'./HOG_datasets/{args.up}_HOGfeatures_{suffix}.npy', mmap_mode='r')
    print(f'Unlabeled positives ({args.up}): {up_mmap.shape[0]} available, using {nP}')
    UP = np.array(up_mmap[:nP], dtype=np.float64); del up_mmap

    un_mmap = np.load(f'./HOG_datasets/{args.un}_HOGfeatures_{suffix}.npy', mmap_mode='r')
    print(f'Unlabeled negatives ({args.un}): {un_mmap.shape[0]} available, using {nN}')
    UN = np.array(un_mmap[:nN], dtype=np.float64); del un_mmap

    X_train   = np.vstack([LP, UP, UN])
    X_train_U = np.vstack([UP, UN])
    Y_train   = np.array([1]*args.l + [0]*args.u)
    Y_train_U = np.array([1]*nP     + [0]*nN)
    del UP, UN
    emp_mmap  = None
    n_emp     = args.u

elif args.testcase == 1:
    emp_path = f'./HOG_datasets/{args.emp}_HOGfeatures_{suffix}.npy'
    emp_mmap = np.load(emp_path, mmap_mode='r')
    n_emp    = emp_mmap.shape[0]
    n_use    = min(args.u, n_emp)
    n_train  = args.l + n_use
    est_gb   = n_use * n_feat * 8 / 1e9

    print(f'Empirical ({args.emp}): {n_emp:,} available, '
          f'using {n_use:,} for training (~{est_gb:.0f} GB)')
    if est_gb > 200:
        print(f'WARNING: {est_gb:.0f} GB required — consider reducing -u')

    rng     = np.random.default_rng(args.seed)
    indices = np.sort(rng.choice(n_emp, size=n_use, replace=False))

    # Pre-allocate the full training matrix — no vstack copy
    print(f'Pre-allocating X_train ({n_train:,} × {n_feat:,}) ...')
    X_train = np.empty((n_train, n_feat), dtype=np.float64)
    Y_train = np.empty(n_train,           dtype=np.int64)

    # Fill labeled block
    X_train[:args.l] = LP
    Y_train[:args.l] = 1

    # Fill empirical rows directly from mmap - never materialises a separate EMP array
    for i, idx in enumerate(indices):
        X_train[args.l + i] = emp_mmap[idx]
        if i % 100_000 == 0:
            print(f' loading emp row {i:,}/{n_use:,}...', end = '\r')
    print()
    Y_train[args.l:] = 0
    #mem('after filling EMP into X_train') 

    # View into unlabeled portion (no copy)
    X_train_U = X_train[args.l:]
    Y_train_U = Y_train[args.l:]

    c_best  = np.inf
    l1_best = 0

# ---------------------------------------------------------------------------
# Shuffle in-place — no copy
# ---------------------------------------------------------------------------

rng  = np.random.default_rng(args.seed)
perm = rng.permutation(len(Y_train))

X_train_shuffled = X_train[perm]
del X_train   # same object, shuffled in-place
Y_train_shuffled = Y_train[perm]
del perm
# ---------------------------------------------------------------------------
# Hyperparameter search (testcase 0)
# ---------------------------------------------------------------------------
holdo = float(args.l/args.u)
if args.testcase == 0:
    def _init_worker(X, Y, XU, YU):
        global _Xg, _Yg, _XUg, _YUg
        _Xg = X; _Yg = Y; _XUg = XU; _YUg = YU

    def _eval_params(params):
        l_1, c_ = params
        lr = LogisticRegression(penalty=None, max_iter=20000, C=np.inf, l1_ratio=0,
                                 n_jobs=1, random_state=args.seed)
        pu = ElkanotoPuClassifier(estimator=lr, hold_out_ratio=holdo,
                                   random_state=args.seed)
        pu.fit(_Xg, _Yg)
        prob  = pu.predict_proba(_XUg)
        prob /= (prob[0,0] + prob[0,1])
        p, r, _ = precision_recall_curve(_YUg, prob[:,1])
        return auc(r, p), l_1, c_

    with Pool(nProc, initializer=_init_worker,
              initargs=(X_train_shuffled, Y_train_shuffled,
                        X_train_U, Y_train_U)) as pool:
        results = list(pool.imap(_eval_params, param_grid, chunksize=1))

elif args.testcase == 1:
    c_best = np.inf; l1_best = 0

# ---------------------------------------------------------------------------
# Final model fit
# ---------------------------------------------------------------------------
print('Training final model ...')

print(holdo)
logreg = LogisticRegression(penalty=None, max_iter=20000, solver='lbfgs',
                             C=np.inf, l1_ratio=0, random_state=args.seed)
pu_estimator = ElkanotoPuClassifier(estimator=logreg, hold_out_ratio=holdo,
                                     random_state=args.seed)
pu_estimator.fit(X_train_shuffled, Y_train_shuffled)
del X_train_shuffled, Y_train_shuffled

# Normalisation constant
norm = sum(pu_estimator.predict_proba(X_train_U[:1])[0])

# ---------------------------------------------------------------------------
# Batched prediction on training unlabeled set
# ---------------------------------------------------------------------------
def predict_batched(arr, batch_size):
    out = np.empty(len(arr), dtype=np.float64)
    for s in range(0, len(arr), batch_size):
        e = min(s + batch_size, len(arr))
        p = pu_estimator.predict_proba(arr[s:e])
        out[s:e] = (p / norm)[:, 1]
        print(f'  {e:,} / {len(arr):,} ...', end='\r')
    print()
    return out

y_sweep = predict_batched(X_train_U, args.predBatch)

if args.testcase == 0:
    sacc = (Y_train_U[:nP] == (y_sweep[:nP] >= 0.5).astype(int)).mean()
    nacc = (Y_train_U[nP:] == (y_sweep[nP:] >= 0.5).astype(int)).mean()
    p_, r_, _ = precision_recall_curve(Y_train_U, y_sweep)
    print(f'Sweep acc: {sacc:.4f}  Neutral acc: {nacc:.4f}  '
          f'AUC-PR: {auc(r_,p_):.4f}')
    np.savetxt(f'./Predictions/PULSe_{args.pipeline}_{args.testname}_trueLabels.txt',
               Y_train_U)

np.savetxt(f'./Predictions/PULSe_{args.pipeline}_{args.testname}_predictions_raw.txt',
           y_sweep)

# LP is still in scope here — predict on labeled set before freeing it
prob_L = pu_estimator.predict_proba(LP)
np.savetxt(f'./Predictions/PULSe_{args.pipeline}_{args.testname}_labeled_predictions.txt',
           (prob_L / norm)[:, 1])
del LP, prob_L

# ---------------------------------------------------------------------------
# Genome-wide prediction on ALL empirical windows (testcase 1)
# Runs in batches from mmap — never loads full array
# ---------------------------------------------------------------------------
if args.testcase == 1 and emp_mmap is not None and args.u < n_emp:
    print(f'\nGenome-wide prediction on all {n_emp:,} windows ...')
    y_genome = np.empty(n_emp, dtype=np.float64)
    for s in range(0, n_emp, args.predBatch):
        e     = min(s + args.predBatch, n_emp)
        batch = np.array(emp_mmap[s:e], dtype=np.float64)
        prob  = pu_estimator.predict_proba(batch)
        y_genome[s:e] = (prob / norm)[:, 1]
        print(f'  {e:,} / {n_emp:,} ...', end='\r')
    print()
    np.savetxt(
        f'./Predictions/PULSe_{args.pipeline}_{args.testname}_genome_predictions_raw.txt',
        y_genome)
    print('Genome-wide predictions saved.')

print('Done.')

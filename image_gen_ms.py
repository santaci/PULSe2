import matplotlib.pyplot as plt
import os
import pandas as pd
import numpy as np
import cv2
import argparse
import time
from multiprocessing import Pool, cpu_count
from functools import partial

parser = argparse.ArgumentParser(description='Generate images from .ms files')
parser.add_argument('-pref',      type=str, help='.ms file prefix',      required=True)
parser.add_argument('-nHap',      type=int, help='Number of haplotypes', required=True)
parser.add_argument('-subFolder', type=str, help='Name of the subfolder', required=True)
parser.add_argument('-out',       type=str, help='Output filename',       required=True)
parser.add_argument('-nProc',     type=int, default=0,
                    help='Number of parallel workers (default: all CPUs)')
parser.add_argument('-imageType', type=str, choices=['mlg', 'hap'], default='mlg',
                    help="'mlg' = diploid MLG images, haplotypes summed in pairs "
                         "(default); 'hap' = haplotype images, one row per haplotype")

# Flexible file selection
group = parser.add_mutually_exclusive_group(required=True)
group.add_argument('-nums',    type=int, nargs='+', help='Explicit list of file numbers')
group.add_argument('-numFile', type=str,            help='Text file with one file number per line')
group.add_argument('-n',       type=int,            help='Number of files (used with -start)')

parser.add_argument('-start', type=int, default=1, help='Start number (used with -n, default: 1)')

args = parser.parse_args()

val   = args.pref
nS    = args.nHap
subf  = args.subFolder
nProc = args.nProc if args.nProc > 0 else cpu_count()
image_type = args.imageType

# Build file index list
if args.nums is not None:
    file_indices = args.nums
elif args.numFile is not None:
    with open(args.numFile, 'r') as fh:
        file_indices = [int(line.strip()) for line in fh if line.strip()]
else:
    file_indices = list(range(args.start, args.start + args.n))

path1 = "./Datasets"


def image_gen(num_text_file, num_strands, nS, val, subf, image_type):
    """
    Identical logic to the original image_gen. Takes val/subf/nS as
    explicit arguments so it is picklable for multiprocessing.
    Returns (num_text_file, img) — file number preserved for ordering.
    """

    path  = f"{path1}/{subf}/{val}_{num_text_file}.ms"

    with open(path, 'r') as file:
        text = file.readlines()

    if len(text) == 0:
        return num_text_file, []

    # Find the '//' line confirmed by 'segsites:' on the next line
    start_idx = None
    for i, line in enumerate(text):
        if line.startswith('//') and i + 1 < len(text) and text[i + 1].startswith('segsites:'):
            start_idx = i
            break

    if start_idx is None:
        return num_text_file, []

    if len(text) <= start_idx + 2:
        return num_text_file, []

    if text[start_idx + 2][:20] == 'trajectory too bigly':
        return num_text_file, []

    segsites = text[start_idx + 2]
    stride   = 2

    Sites = [float(sg) for sg in segsites.strip().split()[1:]]

    if len(text) < start_idx + 3 + num_strands:
        return num_text_file, []

    data = np.zeros((num_strands, len(Sites)))
    for a in range(num_strands):
        binary = text[start_idx + 3 + a].rstrip('\n').rstrip()
        for b in range(len(binary)):
            if binary[b] not in ('0', '1'):
                continue
            data[a][b] = int(binary[b])

    Dataset         = pd.DataFrame(data)
    Dataset.columns = Sites

    dataset = []
    sites   = []

    for col_ in range(Dataset.shape[1]):
        col1 = list(Dataset.iloc[:, col_])
        if sum(col1) > 1 and sum(col1) <= nS - 2:
            dataset.append(col1)
            sites.append(Sites[col_])

    dataset         = pd.DataFrame(dataset)
    dataset         = dataset.T
    dataset.columns = sites
    ## MLGs (skipped for haplotype images)
    if image_type == 'mlg':
        dataset = dataset.groupby(dataset.index // 2).sum()

    err = float('inf')
    idx = None
    for pos in sites:
        error = abs(pos - 0.5)
        if error < err:
            err = error
            idx = sites.index(pos)

    if idx < 250 or len(sites) - idx < 250:
        return num_text_file, []

    window     = 25
    data_range = 500

    DF = dataset.iloc[:, idx - data_range // 2 : idx + data_range // 2]

    all_cols = []
    d = 0

    while 1:
        if d * stride + window >= data_range:
            break

        df    = DF.iloc[:, d * stride : d * stride + window]
        reref = []

        for col in range(df.shape[1]):
            lst  = np.array(df.iloc[:, col])
            sum_ = np.sum(lst)
            if sum_ > int(df.shape[0] / 2):
                lst[lst == 1] = 2
                lst[lst == 0] = 1
                lst[lst == 2] = 0
                reref.append(list(lst))
            else:
                reref.append(list(lst))

        reref_df      = pd.DataFrame(reref).T
        reref_aligned = [list(reref_df.iloc[row, :]) for row in range(reref_df.shape[0])]
        column        = list(np.linalg.norm(reref_aligned, axis=1, ord=1))
        column.sort()
        all_cols.append(column)

        d += 1

    cols_DF = pd.DataFrame(all_cols).T
    img     = np.asmatrix(cols_DF)

    return num_text_file, img


def _worker(num_text_file, num_strands, nS, val, subf, image_type):
    return image_gen(num_text_file, num_strands, nS, val, subf, image_type)


# ---------------------------------------------------------------------------
# Parallel processing
# Pool.imap preserves submission order so the output .npy is identical
# to the serial version as long as we use the same file_indices order.
# ---------------------------------------------------------------------------
worker = partial(_worker, num_strands=nS, nS=nS, val=val, subf=subf,
                 image_type=image_type)

images          = []
element_counter = 0

print(f"Processing {len(file_indices)} files using {nProc} worker(s) "
      f"[{image_type} images]...")

with Pool(processes=nProc) as pool:
    for file_num, image in pool.imap(worker, file_indices, chunksize=8):
        if len(image) == 0:
            print('fail')
        else:
            images.append(image)
            element_counter += 1
            print(element_counter, file_num)

np.save('./Image_datasets/' + args.out + '.npy', np.array(images))
print(f'Number of images: {np.array(images).shape[0]}')

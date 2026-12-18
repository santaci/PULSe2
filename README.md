<div id="top"></div>

<!-- PROJECT LOGO -->
<br />
<div align="center">
  <h3 align="center">PULSe2 Documentation</h3>

  <p align="center">
    A positive-unlabeled learning based tool to find signatures of selection
    <br />
    <a href="https://github.com/santaci/PULSe2/issues">Report Bug</a>
    ·
    <a href="https://github.com/santaci/PULSe2/issues">Request Feature</a>
  </p>
</div>

<!-- TABLE OF CONTENTS -->
<details>
  <summary>Table of Contents</summary>
  <ol>
    <li>
      <a href="#about-the-project">About The Project</a>
      <ul><li><a href="#built-with">Built With</a></li></ul>
    </li>
    <li>
      <a href="#getting-started">Getting Started</a>
      <ul>
        <li><a href="#prerequisites">Prerequisites</a></li>
        <li><a href="#installation">Installation</a></li>
      </ul>
    </li>
    <li><a href="#usage">Usage</a></li>
    <li><a href="#license">License</a></li>
    <li><a href="#contact">Contact</a></li>
  </ol>
</details>

<!-- ABOUT THE PROJECT -->

### Built With
 
* <a href="https://www.python.org/"><img src="https://www.python.org/static/community_logos/python-logo.png" alt="Python" height="30" align="middle"></a> [Python](https://www.python.org/)
 
<p align="right">(<a href="#top">back to top</a>)</p>
 
<!-- GETTING STARTED -->
## Getting Started
 
### Prerequisites
 
Python version 3.11.9 or above is necessary to use this software. Run the following command to check your version.
* check python version
  ```sh
  python --version
  ```
 
### Installation
 
Required python packages: Pandas, Numpy, Scikit-Learn, Scikit-Image, Matplotlib, Pulearn, OpenCV
 
1. Clone the repo
   ```sh
   git clone https://github.com/santaci/PULSe2.git
   ```
2. Go to project directory
   ```sh
   cd PULSe2
   ```
3. Package installation
   ```sh
   pip install pandas numpy scikit-learn scikit-image matplotlib pulearn opencv-python-headless
   ```
 
Reading a VCF (mode **image_gen_vcf**) additionally needs the fast VCF reader (`vcf_fast_reader`), which is built on [vcfpp](https://github.com/Zilong-Li/vcfpp) (header `vcfpp.h`, included in this folder; see the vcfpp repository for its requirements, e.g. htslib). The input VCF must be **bgzipped and tabix-indexed** (`bgzip file.vcf; tabix -p vcf file.vcf.gz`).
 
<p align="right">(<a href="#top">back to top</a>)</p>
 
<!-- USAGE EXAMPLES -->
## Usage
 
All modes are run through the wrapper script `PULSe2.py`, which passes the arguments on to the script for that mode (`image_gen_ms.py`, `image_gen_vcf.py`, `HOG.py`, `train.py`, `calibrate.py`). Keep all of these files in the same folder. `PULSe2.py` can be run from any directory, but the relative folders used below (*Datasets*, *Image_datasets*, *HOG_datasets*, *Predictions*) are taken from the directory you run it in.
 
**Sample data provided with the software**
 
* *Discoal* .ms output files:
 
  * *../PULSe2/Datasets* contains three sample subfolders: *CEU_Neut*, *CEU_Sweep* and *Constant_Sweep*. The user can have as many subfolders as they like with their choice of names.
 
  * *CEU_Neut* (*../PULSe2/Datasets/CEU_Neut*) contains 15 sample neutral replicates with prefix 'neut' (*neut_1.ms, neut_2.ms ... neut_15.ms*)
  * *CEU_Sweep* (*../PULSe2/Datasets/CEU_Sweep*) contains 15 sample sweep replicates with prefix 'Sweep' (*Sweep_1.ms, Sweep_2.ms ... Sweep_15.ms*)
  * *Constant_Sweep* (*../PULSe2/Datasets/Constant_Sweep*) contains 15 sample sweep replicates with prefix 'Sweep' (*Sweep_1.ms, Sweep_2.ms ... Sweep_15.ms*)
* Sample .vcf file:
  * *VCF_datasets* (*../PULSe2/VCF_datasets*) contains the gzipped VCF of chromosome 22 from the CEU genome: *chrom22.vcf.gz* (with its `.tbi` index)
 
**Modes**
 
`PULSe2.py` has 5 modes:
* **image_gen_ms**: generate an input image dataset from simulated replicates
* **image_gen_vcf**: generate an image dataset directly from a bgzipped, indexed VCF (no intermediate .csv files)
* **HOG**: compute Histogram of Oriented Gradients features from an image dataset
* **train**: train and test the *PULSe* model
* **calibrate**: calibrate predictions using the *PULSe* calibration technique
 
> **Note:** the former `preprocess_vcf` mode (VCF > .csv > 500 SNP subfiles) has been removed. `image_gen_vcf` now reads the VCF directly.
 
**Image type (`-imageType`)**
 
Both image generation modes take `-imageType mlg|hap`:
* `mlg` (default): multilocus-genotype images; haplotypes are summed in pairs (values 0/1/2), giving `nHap/2` rows.
* `hap`: haplotype images (values 0/1), giving `nHap` rows.
 
**Use the same image type for the labeled sweeps, the unlabeled/neutral set and the empirical data.** The HOG feature length depends on the image type, so mixed sets will fail or give meaningless predictions. The `ms` and VCF scripts apply the same allele-flipping rule, so images of the same type are directly comparable.
 
**Parallelism (`-nProc`)**
 
`image_gen_ms`, `image_gen_vcf`, `HOG` and `train` accept `-nProc` (number of parallel workers).
 
---
 
## Training with simulated replicates as unlabeled data
 
* Mode: **image_gen_ms**
 
* 1.1.1. Arguments:
  * -pref: .ms file prefix
  * -nHap: number of haplotypes
  * -subFolder: name of the subfolder (inside *Datasets*) that contains the simulations
  * -out: output filename
  * Choose **exactly one** of the following to select the files:
    * -n: number of .ms files to use (optionally with **-start**: start number of .ms files, used together with -n)
    * -numFile: a text file with one file number per line
    * -nums: an explicit list of file numbers, e.g. `-nums 1 2 5 9`
  * -imageType: `mlg` (default) or `hap` (optional)
  * -nProc: number of parallel workers (optional)
 
* 1.1.2. Example run with sample .ms files:
 
   ```sh
   python PULSe2.py -mode image_gen_ms -pref Sweep -nHap 198 -subFolder Constant_Sweep -n 15 -start 1 -out consweep
   ```
   ```sh
   python PULSe2.py -mode image_gen_ms -pref Sweep -nHap 198 -subFolder CEU_Sweep -n 15 -start 1 -out ceusweep
   ```
   ```sh
   python PULSe2.py -mode image_gen_ms -pref neut -nHap 198 -subFolder CEU_Neut -n 15 -start 1 -out ceuneut
   ```
   Haplotype images, selecting files from a list, with 4 workers:
   ```sh
   python PULSe2.py -mode image_gen_ms -pref Sweep -nHap 198 -subFolder CEU_Sweep -nums 1 2 3 -out ceusweep_hap -imageType hap -nProc 4
   ```
 
* 1.1.3. Output files are saved in the *Image_datasets* folder (*../PULSe2/Image_datasets*). The output files from the first three commands are: *consweep.npy*, *ceusweep.npy* and *ceuneut.npy*.
 
 
* Mode: **HOG**
 
* 1.2.1. Arguments:
  * -fileName: image filename prefix (a single image set in *Image_datasets*, `.npy` or `.npz`)
  * -pipeline: P1 or P2
  * -nProc: number of parallel workers (optional)
  * -out: output prefix (optional; default `HOG_datasets/<fileName>`)
 
* 1.2.2. Example run with sample image dataset files:
 
   ```sh
   python PULSe2.py -mode HOG -fileName consweep -pipeline P2
   ```
   ```sh
   python PULSe2.py -mode HOG -fileName ceusweep -pipeline P2
   ```
   ```sh
   python PULSe2.py -mode HOG -fileName ceuneut -pipeline P2
   ```
 
* 1.2.3. Output files are saved in the *HOG_datasets* folder (*../PULSe2/HOG_datasets*): *consweep_HOGfeatures_0_6163.npy*, *ceusweep_HOGfeatures_0_6163.npy* and *ceuneut_HOGfeatures_0_6163.npy*.
* The feature suffix is `0_6163` for pipeline P2 and `1_9163` for pipeline P1.
 
* Mode: **train**
 
* 1.3.1. Arguments:
  * -u: number of samples in the unlabeled set
  * -l: number of samples in the labeled set
  * -lp: labeled positive filename prefix
  * -pipeline: P1 or P2
  * -testcase: 0: simulated unlabeled set, 1: empirical unlabeled set
  * -testname: test name
 
  * --p: percentage of positives in the unlabeled set (testcase 0 only)
  * --up: unlabeled positive filename prefix (testcase 0 only)
  * --un: unlabeled negative filename prefix (testcase 0 only)
 
  Optional (all testcases):
  * -nProc: number of parallel workers
  * -seed: random seed
  * -predBatch: batch size for prediction
  * -fillChunk: chunk size for filling the training matrix
 
* 1.3.2. Example run with sample image dataset files:
 
   ```sh
   python PULSe2.py -mode train -u 28 -l 14 -lp consweep -pipeline P2 -testcase 0 -testname simTest --p 50 --up ceusweep --un ceuneut
   ```
**Warning: due to the low number of images in this sample run, it sometimes fails. Re-run a few times if necessary. With enough samples (at least 100 each for labeled and unlabeled), this issue will not occur.**
 
* 1.3.3. Output predictions and true labels are saved in the *Predictions* folder (*../PULSe2/Predictions*): *PULSe_P2_simTest_predictions_raw.txt*, *PULSe_P2_simTest_labeled_predictions.txt* and *PULSe_P2_simTest_trueLabels.txt*. Users can use these values for empirical testcase(s).
 
* Mode: **calibrate**
 
* 1.4.1. Arguments:
  * -testname: test name
  * -pipeline: P1 or P2
  * -testcase: 0: simulated unlabeled set, 1: empirical unlabeled set
  * -T: calibration threshold
 
* 1.4.2. Example run:
 
   ```sh
   python PULSe2.py -mode calibrate -testname simTest -pipeline P2 -testcase 0 -T 0.3
   ```
 
* 1.4.3. Output calibrated predictions are saved in the *Predictions* folder: *PULSe_P2_simTest_predictions_calibrated.txt*
 
---
 
## Training with empirical genome as unlabeled data
 
The empirical workflow is: **image_gen_vcf** (once per chromosome) > **HOG** (all chromosomes together) > **train** (testcase 1) > **calibrate**. The labeled sweep set is built and HOG-processed as in section 1 (steps 1.1 and 1.2), with the **same `-imageType`** as the empirical images.
 
* Mode: **image_gen_vcf**
 
* 2.1.1. Arguments:
  * -fileNameVCF: bgzipped, tabix-indexed VCF (`.vcf.gz`)
  * -out: output prefix, including the folder (e.g. `Image_datasets/chr22`)
  * -nHap: number of haplotypes (2 × number of diploid samples used)
  * -chromName: chromosome name as written in the VCF, used for the region query (e.g. `22` or `chr22`)
  * -imageType: `mlg` (default) or `hap` (optional)
  * -stride: outer window stride in SNPs (optional)
  * -winSNPs: outer window size in SNPs (optional; default 500)
  * -nProc: number of parallel workers (optional)
  * --noSingletonFilter: keep singleton sites (optional; by default singletons are removed)
 
* 2.1.2. Example run with sample file (one call per chromosome):
 
   ```sh
   python PULSe2.py -mode image_gen_vcf -fileNameVCF VCF_datasets/chrom22.vcf.gz -out Image_datasets/chr22 -nHap 198 -chromName 22 -imageType mlg -nProc 4
   ```
 
* 2.1.3. Output files are saved with the prefix given in `-out`. From the command above, the image dataset *Image_datasets/chr22.npz* and the corresponding genome positions *Image_datasets/chr22_pos.txt* are created.
 
* Mode: **HOG** (genome-wide, per-chromosome image files)
 
* 2.2.1. Arguments:
  * -pipeline: P1 or P2
  * -chroms: chromosome names (the part of the file name between the prefix and suffix)
  * -imgPref: path prefix before the chromosome name
  * -imgSuf: suffix after the chromosome name (before `.npz`/`.npy`)
  * -out: output prefix
  * -nProc: number of parallel workers (optional)
  * -keepTmp: keep the per-chromosome temporary HOG files (optional)
 
* 2.2.2. Example run (image files `Image_datasets/chr22.npz`, so prefix `Image_datasets/chr`, chromosome `22`, empty suffix):
 
   ```sh
   python PULSe2.py -mode HOG -pipeline P2 -chroms 22 -imgPref Image_datasets/chr -imgSuf "" -out HOG_datasets/empTestImg -nProc 4
   ```
   With several chromosomes, list them all: `-chroms 1 2 3 ... 22`. If you saved your images as e.g. `chr22_hap.npz`, use `-imgSuf _hap`.
 
* 2.2.3. Output files are saved in the *HOG_datasets* folder: *empTestImg_HOGfeatures_0_6163.npy*.
 
* Mode: **train**
 
* 2.3.1. Arguments:
  * -u: number of samples in the unlabeled set
  * -l: number of samples in the labeled set
  * -lp: labeled positive filename prefix
  * -pipeline: P1 or P2
  * -testcase: 1 (empirical unlabeled set)
  * -testname: test name
 
  * --emp: empirical HOG filename prefix (testcase 1 only)
  * -C: C value (testcase 1 only)
  * -L1: L1 ratio (testcase 1 only)
 
  Optional: -nProc, -seed, -predBatch, -fillChunk (as in 1.3.1).
 
* 2.3.2. Example run:
 
   ```sh
   python PULSe2.py -mode train -u 20 -l 14 -lp consweep -pipeline P2 -testcase 1 -testname empTest --emp empTestImg -C 1 -L1 0
   ```
**Warning: due to the low number of images in this sample run, it sometimes fails. Re-run a few times if necessary. With enough samples (at least 100 each for labeled and unlabeled), this issue will not occur.**
 
* 2.3.3. Output predictions are saved in the *Predictions* folder: *PULSe_P2_empTest_predictions_raw.txt* and *PULSe_P2_empTest_labeled_predictions.txt*. Genome positions for each prediction are in the `_pos.txt` file written by **image_gen_vcf**.
 
* Mode: **calibrate**
 
* 2.4.1. Arguments:
  * -testname: test name
  * -pipeline: P1 or P2
  * -testcase: 1 (empirical unlabeled set)
  * -T: calibration threshold
 
* 2.4.2. Example run:
 
   ```sh
   python PULSe2.py -mode calibrate -testname empTest -pipeline P2 -testcase 1 -T 0.3
   ```
* 2.4.3. Output calibrated predictions are saved in the *Predictions* folder: *PULSe_P2_empTest_predictions_calibrated.txt*
 
<p align="right">(<a href="#top">back to top</a>)</p>
 
<!-- LICENSE -->
## License
 
Distributed under the MIT License. See `LICENSE.txt` for more information.
 
<p align="right">(<a href="#top">back to top</a>)</p>
<!-- CONTACT -->
## Contact

Cindy G. Santander - cindy.santander@cantab.net

<p align="right">(<a href="#top">back to top</a>)</p>

<!-- MARKDOWN LINKS & IMAGES -->
[Python.org]: https://data-science-blog.com/wp-content/uploads/2022/01/python-logo-header-1030x259.png
[Python-url]: https://www.python.org/

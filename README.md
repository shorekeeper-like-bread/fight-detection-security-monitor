# Fight Detection Security Monitor

[![CI](https://github.com/shorekeeper-like-bread/fight-detection-security-monitor/actions/workflows/ci.yml/badge.svg)](https://github.com/shorekeeper-like-bread/fight-detection-security-monitor/actions/workflows/ci.yml)

A local, offline web app that watches a phone camera, USB webcam or video file and raises an alarm when it sees a fight or someone entering a restricted zone. People are shown as skeletons on a black background, and the original picture is never written to disk.

![Two simulated people start to fight: the violence score rises past the threshold and the alarm bar appears](docs/images/fight-alarm.webp)

*The real app watching two simulated skeletons. Clips it saves of real people look like this too. The interface is in Vietnamese; "ẨU ĐẢ" means "fight".*

Step-by-step guide: [QUICK_START.md](QUICK_START.md). The interface is in Vietnamese, and the guide explains each label in English.

> This is an assistive tool, not a replacement for a human guard. It misses many real fights. See the results below before relying on it.

## Features

- Fight detection from body keypoints only (YOLO11 pose + ByteTrack), combining a hand-written motion formula with a small temporal network trained on real clips
- Restricted zones drawn on the page, with dwell time
- Alerts for a lost signal or a covered lens, and automatic correction of sideways or upside-down video
- Three privacy modes; saved clips contain skeletons on black only
- No cloud services and no CDN; the server listens on `127.0.0.1`

## Install and run (Windows 11, Python 3.12)

```powershell
.\setup.bat
.\run.bat
```

An NVIDIA GPU is recommended. Without one the app falls back to a smaller pose model.

## Results

Measured on 650 public clips with 5-fold cross-validation. Clips from the same scene always stay in the same fold, so every clip is scored by a network that never saw its scene. The decision levels were picked after looking at these same results, so expect slightly worse numbers in practice.

| | AIRTLab: fights caught | AIRTLab: false alarms | Surveillance: fights caught | Surveillance: false alarms |
|---|---|---|---|---|
| Formula only | 62% | 51% | 17% | 1% |
| Formula + network | 71% | 11% | 32% | 2% |
| Formula + network, trained without that dataset | 63% | 25% | 17% | 2% |

AIRTLab's non-violent clips were recorded to be confusing (hugs, high fives, cheering). The surveillance clips are only 2 seconds long, which is short for this detector. False alarms per hour on ordinary footage have not been measured for the combined version.

## Train the network yourself

The trained weights and the extracted skeletons are not included. Without `models/fightnet.pt` the app uses the formula alone.

```powershell
.venv\Scripts\python.exe -X utf8 tools\train_fight.py extract airtlab <violent> <non-violent> --group stem
.venv\Scripts\python.exe -X utf8 tools\train_fight.py extract camera <fight> <noFight> --group scene
.venv\Scripts\python.exe -X utf8 tools\train_fight.py train airtlab camera
copy training\fightnet.pt models\
```

## Tests

```powershell
.venv\Scripts\python.exe -B -X utf8 -m pytest tests
```

They use simulated skeletons and a fake camera, so no pose model or real footage is needed. CI runs them on Windows without a GPU.

## Datasets and credits

- [AIRTLab dataset](https://github.com/airtlab/A-Dataset-for-Automatic-Violence-Detection-in-Videos), released for research and educational purposes. M. Bianculli et al., *A dataset for automatic violence detection in videos*, Data in Brief 33 (2020), [doi:10.1016/j.dib.2020.106587](https://doi.org/10.1016/j.dib.2020.106587)
- [Surveillance Camera Fight Dataset](https://github.com/seymanurakti/fight-detection-surv-dataset), MIT License. Ş. Aktı, G.A. Tataroğlu, H.K. Ekenel, *Vision-based Fight Detection from Surveillance Cameras*, IPTA 2019
- [Ultralytics YOLO11](https://github.com/ultralytics/ultralytics), AGPL-3.0. The pose weights are downloaded by `setup.bat` and are not part of this repository

## License

[AGPL-3.0](LICENSE), the same license as Ultralytics YOLO11, which this app is built on.

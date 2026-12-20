# CESG-benchmark

## SNUS dataset

The Scene Negation Understanding under Safety Cognition (SNUS) dataset contains 12,118 image–caption pairs. Each English caption describes safety-related objects, attributes or relationships that are missing from a scene.

| Split | Pairs | Annotations | Images |
| --- | ---: | --- | --- |
| Training and validation combined | 10,318 | [train_caption.json](SNUS/annotations/train_caption.json) | [Six ZIP files](SNUS/README.md#image-downloads) |
| Test | 1,800 | [test_caption.json](SNUS/annotations/test_caption.json) | [SNUS_test.zip](https://github.com/ktjzy/CESG-benchmark/releases/download/snus-dataset-v1.0/SNUS_test.zip) |

[Dataset layout and loading example](SNUS/README.md) · [Image downloads and SHA-256 checksums](https://github.com/ktjzy/CESG-benchmark/releases/tag/snus-dataset-v1.0)

## SNUS annotation software

The SNUS annotation tool supports three-person review of safety-related omissions in images. Two annotators write independent Chinese descriptions. A third reviewer checks the image and locks a human draft before optionally requesting GPT-4o suggestions. The reviewer decides which statements to save.

- [Download the Windows x64 package](https://github.com/ktjzy/CESG-benchmark/releases/download/snus-annotation-v6.0.0/SNUS_Annotation_V6_Windows.zip)
- [Source code and tests](SNUS_Annotation/)
- [中文使用说明](SNUS_Annotation/README.md)
- [Release notes and checksums](https://github.com/ktjzy/CESG-benchmark/releases/tag/snus-annotation-v6.0.0)

### Quick start

Extract the Windows package and run `SNUS_Annotation_V6.exe` on each computer. Use the same workgroup code and TCP port on a trusted local network. Start the stations in the order shown below.

| Station | Setup | Task |
| --- | --- | --- |
| Annotator C | Generate a workgroup code, select a new JSON file and start listening. | Check the two human descriptions, lock the draft, review and save. |
| Annotator B | Enter the IP address of station C. | Independently describe the image without seeing the text from station A. |
| Annotator A | Enter the IP address of station B and load the image folder. | Write the initial description and send the task to station B. |

For a local trial, run `单机联调.cmd` to open all three roles on one Windows computer. Wait for all three stations to connect before starting. Keep all stations online until the final review is complete.

Only station C can request model assistance. The optional feature sends a resized image with metadata removed to OpenAI, followed by a request to turn the model's checklist into a caption. It requires a user-provided API key and may incur charges. Human-only review works without an API key. Use only images that you are authorized to share.

### Development

Use Python 3.12 in a Windows virtual environment. From the repository root, run the following commands in PowerShell.

```powershell
Set-Location SNUS_Annotation
python -m pip install -r requirements.txt
python -B src/main.py
```

Run `python -B src/main.py --self-check` to test three local processes using synthetic images and simulated model responses. See `tests/` for network, workflow, editor and API tests. The build script `build.ps1` packages the Windows executable and runs the same self-check.

The Windows package contains the annotation software only. Download the dataset separately using the links above.

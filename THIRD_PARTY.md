# Third-party components

Slideproof uses the following components at runtime. The source repository distributes the application, setup scripts, dependency pins, a model checksum manifest and original test generators. Runtime packages, model weights, system fonts and the LibreOffice application are installed separately.

| Component | Use and upstream notices |
| --- | --- |
| PyMuPDF / MuPDF | Rasterizes PDF pages for browser previews. PyMuPDF is offered under GNU AGPLv3 or a separate commercial license. This project uses the open-source licensing route. [PyMuPDF](https://github.com/pymupdf/PyMuPDF) · [Artifex licensing](https://artifex.com/licensing/) |
| LibreOffice | Separate executable used for legacy PPT conversion, native layout and PDF export. The installer verifies the macOS signature. The suite includes components under several licenses. [LibreOffice licenses](https://www.libreoffice.org/about-us/licenses/) |
| OPUS-MT and Argos model packages | The model packages used for English–Chinese and English–French in both directions credit Jörg Tiedemann and Santhosh Thottingal and identify the original models as CC BY 4.0. The setup script checks the selected files and retains each package's README and metadata alongside the weights. [Original paper](https://aclanthology.org/2020.eamt-1.61/) · [Argos model index](https://github.com/argosopentech/argospm-index) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| Apple Translation and system fonts | The Swift bridge invokes Apple's system translation framework. Supported languages depend on the user's installed language packs. Fonts are read from the local system for rendering. [Apple Translation](https://developer.apple.com/documentation/translation) |
| Python packages | Includes Flask and Waitress for the local service, CTranslate2 and SentencePiece for machine translation, and lxml, python-pptx, Pillow and olefile for document handling and testing. See the [pinned versions](requirements.txt) and each installed distribution's license files for its terms. |

# TarDAL source and license

- Upstream: <https://github.com/JinyuanLiu-CV/TarDAL>
- Checked fork: <https://github.com/NorthBridgeAthlon64/TarDAL-Poss>
- Commit used for cross-check: `402b7c27bbfdf3a5c813e348e583706fb8b36614`
- License: GNU GPL v3 (`LICENSE` in this directory)

Only the inference generator was adapted into `nightlens/tardal_net.py`.
Discriminators, training losses, datasets, backend, and frontend from the
upstream repository are not vendored.

## Weights

`tardal-dt.pth` is downloaded once by the operator and placed under
`weights/v1/`; runtime code never downloads it.

- URL: <https://github.com/JinyuanLiu-CV/TarDAL/releases/download/v1.0.0/tardal-dt.pth>
- Size: 1,202,363 bytes
- SHA-256: `887b12bd9928ee87c17cbc3cbaef5079778a678e437cba91d607b1fa66856834`

`mask-u2.pth` is kept for the batch manifest's weight audit. The fusion
inference path does not use it.

- URL: <https://github.com/JinyuanLiu-CV/TarDAL/releases/download/v1.0.0/mask-u2.pth>
- Size: 4,819,397 bytes
- SHA-256: `efb2c61c8498c8c9eae1f1bbfe1edff00e3255e2df1f45b78e298dd01dcf2bd6`

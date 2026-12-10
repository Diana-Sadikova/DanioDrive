# DanioDrive 1.7.0 release verification

[По-русски](RELEASE-CHECK.ru.md)

## Application and installers

The English and Russian programs were opened from the application payloads extracted from the final Windows x64 installers. The Windows installation wizard itself was not run in the user's profile. In both applications, the Process recording button processed all 756 frames of Liu S2 in each detector mode. The four corners, fixed-camera flag, wall band and search margin were held constant. New recordings started with the silhouette option off. The setting was saved, restored on reopening, and cleared for a light fish. Results saved with version 1.6.0 could still be opened.

## Published examples

Each released source edition processed the following six configurations. Each row was compared frame by frame for timestamps, segment, coordinates, gaps, displacement and, where applicable, contour membership. The two editions use their own language for contour labels. Each complete CSV has a language-specific SHA-256 hash.

| Input | Detector | Frames with a position in each edition | Input frames |
|---|---|---:|---:|
| S9 | Annular, silhouette | 67 | 67 |
| Cory | Annular, silhouette | 3,515 | 3,857 |
| Danio-turn | Annular, standard | 891 | 900 |
| Danio-slow-swim | Annular, standard | 1,370 | 1,440 |
| Liu S2 | Square, standard | 756 | 756 |
| Liu S2 | Square, silhouette | 709 | 756 |

These counts measure coverage. The English and Russian engines returned identical numeric positions and gaps for every frame. The English reference files came from the English engine. [English reference tables](Videos/Reference/EN/) · [Hashes and geometry files](Videos/verification.json)

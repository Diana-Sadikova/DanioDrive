# Example recordings and settings

[Illustrated user guide](../User-Guide.en.pdf)

[Русская инструкция](README.ru.md)

Open the original in DanioDrive or watch the full tracking preview in a media player. Every preview linked below has English captions. Counts indicate how many frames have an automatic coordinate.

| Recording | Original | Preview | Frames with a position |
|---|---|---|---|
| 01-S9 — Mexican cave tetra | [MP4](01-S9/s9-original.mp4) | [MP4](01-S9/s9-tracking-EN.mp4) | 67/67 |
| 02-Cory — Bronze corydoras | [MP4](02-Cory/cory-original.mp4) | [MP4](02-Cory/cory-tracking-EN.mp4) | 3515/3857 |
| 03-Danio-turn — Zebrafish, reversal | [MP4](03-Danio-turn/turn-original.mp4) | [MP4](03-Danio-turn/turn-tracking-EN.mp4) | 891/900 |
| 04-Danio-slow-swim — Zebrafish, slow swimming | [MP4](04-Danio-slow-swim/slow-swim-original.mp4) | [MP4](04-Danio-slow-swim/slow-swim-tracking-EN.mp4) | 1370/1440 |
| 05-Liu-S2 — Zebrafish, square arena | [MP4](05-Liu-S2/liu-s2-original.mp4) | [MP4](05-Liu-S2/liu-s2-tracking.mp4) | 756/756 · 709/756 |

## Annular arena — four recordings

Select **Annular arena**. Enter all coordinates in source pixels. The inner circle values are centre X, centre Y and radius. For **Contour 2…**, enter centre X, centre Y, horizontal radius, vertical radius and search margin. Apply the contour. Enable **Track dark fish silhouette** for S9 and Cory. In the other two recordings use only the inner circle and leave this option off.

| File | Inner circle | Outer ellipse | Dark silhouette |
|---|---|---|---|
| S9 | 323.2, 291.8, 121 | 331.5, 294.5, 232.5, 252.5, 8 | On |
| Cory | 563.1, 337.9, 69 | 586.5, 367, 320.5, 313, 8 | On |
| Danio-turn | 449, 253, 163.2 | One contour | Off |
| Danio-slow-swim | 503, 245, 179.2 | One contour | Off |

Cory frame 3214 is an example of a wall reflection attracting the tracker. In Danio-turn the automatic left reversal occurs at 30.000 s and the observer mark at 30.067 s. Danio-slow-swim shows a fish moving slowly near arena markings and then swimming away.

## Square arena — Liu S2

Choose **Square arena**, **Darker than background** and **Fixed camera**. Mark the following four corners clockwise from the top left in source pixels: (43, 0), (305, 1), (305, 283), (45, 287). Use one contour, a 20% wall band and a 0 px search margin. Run once with **Track dark fish silhouette** off and once with it on. The full preview shows the arena alongside two identical magnified crops, each bearing the point from its own detector. On frames with no point, the relevant panel reads “No position”.

## Reference data

To replay all five inputs and both square settings, use `replay.py --language EN` with the output-folder argument described in the [illustrated user guide, page 9](../User-Guide.en.pdf). The six English CSVs and geometry files are in [Reference/EN](Reference/EN/). Trajectories use semicolons. `x_frame_px` and `y_frame_px` are source-pixel coordinates. A missing coordinate is an empty field. [Machine-readable settings](settings.json) · [Verification results](verification.json)

## Sources and rights

- **S9.** Video by Theresa Burt de Perera. Additional file 9 in Ghysen A., Dambly-Chaudière C., Raible D. (2007), *Making sense of zebrafish neural development in the Minervois*. The publisher identifies the videographer and specifies CC BY 2.0. The displayed MOV frames were converted to H.264 MP4, retaining timing and pixel aspect ratio. The preview adds the tracking result and captions. [Publisher and supplement](https://doi.org/10.1186/1749-8104-2-15) · [CC BY 2.0](https://creativecommons.org/licenses/by/2.0/)
- **Cory.** Megumi Matsuo, Yasuhiro Kamei and Shoji Fukamachi (2021), *Video File S4*. The input is a copy of the authors’ MP4. The preview adds the tracking result and captions. [Original film](https://doi.org/10.6084/m9.figshare.15048029.v1) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)
- **Danio-turn and Danio-slow-swim.** Diana G. Sadikova (Диана Габдельфартовна Садикова) recorded these videos in 2012 at the Institute of Cell Biophysics, Russian Academy of Sciences, Pushchino, Russia. As rights holder, she releases both one-minute excerpts and both tracking previews under **CC BY 4.0**. Credit Diana G. Sadikova, identify the clip, link to the license and indicate changes when sharing an adaptation. Source frames 2,116–3,015 and 354–1,793, respectively, inclusive. The H.264 excerpts retain the original image dimensions (864 × 480), frame order and relative timing. The previews add the automatic tracking result and captions. [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)
- **Liu S2.** Liu C.-X. et al. (2018), *CRISPR/Cas9-induced shank3b mutant zebrafish display autism-like behaviors*. Molecular Autism 9, 23. Additional file 3, Movie S2. The publisher’s MP4 is included unchanged apart from the filename. The preview adds magnified views, English captions and the two automatic tracking overlays. [Article and supplement](https://doi.org/10.1186/s13229-018-0204-x) · [Publisher’s MP4](https://static-content.springer.com/esm/art%3A10.1186%2Fs13229-018-0204-x/MediaObjects/13229_2018_204_MOESM3_ESM.mp4) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)

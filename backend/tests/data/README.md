# Test data

`upstream_shirt_specification.json` is a real specification file from
[GarmentCode](https://github.com/maria-korosteleva/GarmentCode)
(`assets/Patterns/shirt_mean_specification.json`, BSD-3-Clause-Clear), vendored
unmodified.

It exists because the spec checker used to be written against the mock engine's
*invented* schema — nested edge endpoints `[[a, a], [b, b]]` — while GarmentCode
writes flat pairs `[a, b]` with a closing `[n, 0]` edge. The first real model
output crashed the checker (`TypeError: 'int' object is not iterable`); this file
keeps that from happening again.

# Deferred work

Work agreed to be done later, without priority (as of 2026-11-02). The decompilation's deferred work is in zax-decomp's `docs/TODO.md`.

## Editor and zaxtools

- **Own graphics**: done 2026-10-29 (CLAUDE.md step 35; the 8-bit game test and raw textures: step 38, 2026-10-30). Left: the loader's TGA filters before the encoder (crop 6, alpha threshold 3, un-premultiply 7) are not applied (the project owner's decision); models with several rotations, shadow layers or a default object (characters) are not made; own textures in sizes other than 128×128 in a surface are not tested.
- **Warning for a "Warped" surface with the game's own mini map** (2026-11-01, `zax-decomp/docs/ORIGINAL_BUGS.md` 2.40): a level with a surface of render type "Warped" ends the game when the game draws its mini map while the level is started with `/Map` (Level → Test in game, the launcher). The level check (or Test in game) should warn when File → let the game draw the mini map is on and the level has such a surface; the editor's own mini map avoids it. The editor does not offer "Warped" in its surface dialog today, so only edited fields reach it.
- **Spray can "Collision" as the port's rule** (review 5, P68-2, 2026-11-22): the editor's box keeps only the model's own Collideable. The port's ED-16 rule picks the model before the point is tested and widens the free test by the model's shape (16 / 48 plus its half diagonal), its box is on by default, and ED-19a adds "Keep way paths free". A backport item (zax-redone `reimpl/src/edit_spray.cpp`); until then `zaxeditor/spray.py` names the difference.
- **Hashes for the macOS package's pins** (review 5, P63-5, 2026-11-22): `tools/package_macos.sh` installs its pins by version only; Windows uses `--require-hashes`. Needs a `macos-requirements.txt` with the PyPI hashes of the arm64 wheels (all supported CPython versions), made from PyPI's published digests.
- **One shared sentence for the name syntax in the field help** (review 5, P58-7, 2026-11-22): about 15 entries of
  `zaxtools/fieldhelp.py` (1517-1658) each carry "Accepts part names, comma lists, ranges like "Name#1-5#", "$Trigger", …"
  inside their own translation string, and 1053, 1071, 1290, 1536 use shorter wordings. A shared sentence would need
  `help_text`/`correction_text` to compose texts (and the German strings to be split); a change of the syntax has to
  be made in each entry until then.
- **vmtest.py `--file SOURCE=TARGET`** (review 5, P66-3): zax-testtools splits at the first `=`; the editor refuses a source path with `=` until vmtest uses `rpartition`.

---
name: kicad11-diff
description: Show what changed in a KiCad board or schematic, item by item (R1 moved 5 mm, R2 value 10K to 2K2) and as a picture with the changes boxed, against a git revision or another file; and merge boards by item in git merge or rebase. Use to review a KiCad change, to check what an edit or script really did, to describe a commit that touches KiCad files, or when a .kicad_pcb has a merge conflict.
---

# kicad11-diff

Text diffs of KiCad files are unreadable, and a tool that rewrites the file changes thousands of lines without changing
the design. This compares the designs. Needs `kicad11-cli` (`setup.sh`).

```
D=~/.claude/skills/kicad11-diff/scripts
python3 $D/review.py board.kicad_pcb                       # working copy against HEAD
python3 $D/review.py board.kicad_sch --rev main~3 -o diffs/     # root sheet: covers its sub-sheets; pictures in diffs/
python3 $D/review.py old.kicad_pcb new.kicad_pcb -o diffs/
```

Exit 0: no change, 5: changed. Pictures are SVG, the new design with orange (modified), green (added) and red (removed)
boxes; to view one as an image, open it in a browser. Project settings (severities, net classes, library tables) are
left out unless `--all`.

Use it **after every scripted edit** of a board: the list must hold what was intended and nothing else.

## Merging boards

```
sh $D/merge-board.sh --install                  # in the clone: git merge and rebase then merge .kicad_pcb by item
sh $D/merge-board.sh BASE OURS THEIRS [OUT]     # by hand
```

Changes to different items combine. When both sides changed the same item git reports a conflict; the file then holds
the merge with **our** version of those items and no conflict markers: decide, fix, `git add`. A KiCad 10 board stays
in KiCad 10 format. Run DRC after a merge: two good halves can still collide.

**Schematics are not merged this way:** KiCad needs the other sheets beside the file, which git does not provide. Git's
text merge works for changes to different symbols; check the result with `review.py --rev` for both parents, and ERC.

## Why not KiCad's own

`kicad-cli pcb diff --format png` in this build draws a cropped view without the changed part, so `review.py` boxes the
changes from the JSON diff over a normal plot. `kicad-cli mergetool` needs the GUI; the merge driver here uses the
command KiCad's own git integration calls.

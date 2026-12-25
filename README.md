# The skills have moved

The KiCad skills that were on this branch are now in **[brdmaker/BrdSkills](https://github.com/brdmaker/BrdSkills)**
(private), together with the SolidCraft skills. Edit them only there.

    git clone --depth 1 https://github.com/brdmaker/BrdSkills ~/brdskills
    ~/brdskills/install.sh -f        # -f switches links that still point to a clone of this branch

In a Claude Code cloud session, add the repository to the session instead; the skills load from it.

The KiCad builds stay in this repository, on the branches `binaries` (10.0.8) and `binaries-11.0.0-rc1`.

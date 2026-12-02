;; fulcrumGuardRing.il -- tap guard rings
;;
;;   fulcrumGuardRingBox(cv tech x1 y1 x2 y2 type)  draw a closed ring whose
;;       outer edge is the box; type "p" = P+ substrate tap (NMOS, ties to VSS),
;;       "n" = N+ well tap inside an n-well (PMOS, ties to VDD).
;;   fulcrumGuardRingSelected(@optional (techName "sky130") (clear 1.0) (type "p"))
;;       Layout XL helper: rings the current selection with `clear` microns of
;;       space between the selection's bounding box and the ring's inner edge.
;;
;; Ring cross-section: tap diffusion (tapWidth) + implant + licon cuts + li1 +
;; mcon cuts + met1, so the ring can be strapped on either metal.  Vertical
;; cut arrays stop short of the corners so cuts from two sides never merge.

procedure(fulcrumGuardRingBox(cv tech x1 y1 x2 y2 type)
  let((tw cs imp m sides x1i y1i x2i y2i)
    tw = tech->tapWidth
    cs = tech->contSize
    imp = if(type == "p" 'pimp 'nimp)
    m = (tw - cs) / 2.0
    ;; tap diffusion and implant, four sides
    sides = list(list(x1 y1 x2 y1 + tw)  list(x1 y2 - tw x2 y2)
                 list(x1 y1 + tw x1 + tw y2 - tw)  list(x2 - tw y1 + tw x2 y2 - tw))
    foreach(sd sides
      fulcrumRect(cv tech 'tap nth(0 sd) nth(1 sd) nth(2 sd) nth(3 sd))
    )
    fulcrumRect(cv tech imp x1 - tech->impDiffEnc y1 - tech->impDiffEnc x1 + tw + tech->impDiffEnc y2 + tech->impDiffEnc)
    fulcrumRect(cv tech imp x2 - tw - tech->impDiffEnc y1 - tech->impDiffEnc x2 + tech->impDiffEnc y2 + tech->impDiffEnc)
    fulcrumRect(cv tech imp x1 - tech->impDiffEnc y1 - tech->impDiffEnc x2 + tech->impDiffEnc y1 + tw + tech->impDiffEnc)
    fulcrumRect(cv tech imp x1 - tech->impDiffEnc y2 - tw - tech->impDiffEnc x2 + tech->impDiffEnc y2 + tech->impDiffEnc)
    ;; contact stacks: horizontal sides run corner to corner, vertical sides stop short
    foreach(hs list(y1 + m  y2 - m - cs)
      fulcrumCutArray(cv tech 'cont cs tech->contSpace x1 + m hs x2 - m hs + cs)
      fulcrumRect(cv tech 'li x1 + m - 0.08 hs x2 - m + 0.08 hs + cs)
      fulcrumCutArray(cv tech 'lic tech->licSize tech->licSpace x1 + m hs x2 - m hs + cs)
      fulcrumRect(cv tech 'm1 x1 + m - 0.06 hs - 0.06 x2 - m + 0.06 hs + cs + 0.06)
    )
    foreach(vs list(x1 + m  x2 - m - cs)
      fulcrumCutArray(cv tech 'cont cs tech->contSpace vs y1 + tw + 0.1 vs + cs y2 - tw - 0.1)
      fulcrumRect(cv tech 'li vs y1 + m vs + cs y2 - m)
      fulcrumCutArray(cv tech 'lic tech->licSize tech->licSpace vs y1 + tw + 0.1 vs + cs y2 - tw - 0.1)
      fulcrumRect(cv tech 'm1 vs - 0.06 y1 + m vs + cs + 0.06 y2 - m)
    )
    ;; PMOS: the n-well covers the ring and everything inside it
    when(type == "n"
      fulcrumRect(cv tech 'nwell x1 - tech->nwellDiffEnc y1 - tech->nwellDiffEnc
                  x2 + tech->nwellDiffEnc y2 + tech->nwellDiffEnc)
    )
    list(list(x1 y1) list(x2 y2))
  )
)

procedure(fulcrumGuardRingSelected(@optional (techName "sky130") (clear 1.0) (type "p"))
  ;; Ring the selected figures/instances in the current edit window.
  let((cv sel tech llx lly urx ury tw bb)
    cv = geGetEditCellView()
    sel = geGetSelSet()
    unless(sel error("fulcrumGuardRingSelected: select the devices to ring first\n"))
    tech = fulcrumTech(techName)
    tw = tech->tapWidth
    llx = 1e9  lly = 1e9  urx = -1e9  ury = -1e9
    foreach(obj sel
      bb = obj~>bBox
      llx = min(llx caar(bb))   lly = min(lly cadar(bb))
      urx = max(urx caadr(bb))  ury = max(ury cadadr(bb))
    )
    printf("fulcrumGuardRing: %d objects, box (%.3f %.3f) (%.3f %.3f)\n"
           length(sel) llx lly urx ury)
    fulcrumGuardRingBox(cv tech llx - clear - tw lly - clear - tw
                        urx + clear + tw ury + clear + tw type)
  )
)

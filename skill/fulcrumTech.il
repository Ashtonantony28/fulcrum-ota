;; fulcrumTech.il -- layer and rule tables for the Fulcrum SKILL layout generators
;;
;; Every generator in this directory reads layers and design rules from here,
;; so porting to another PDK means adding one entry to fulcrumTechTable.
;;
;;  * "sky130" : SkyWater SKY130 (rules from the SKY130 periphery rule manual;
;;               the generated geometry is DRC-checked with Magic in CI).
;;  * "gpdk045": Cadence Generic 45 nm PDK, the PDK most university Virtuoso
;;               installs ship.  Layer names match gpdk045; the rule numbers are
;;               conservative placeholders -- check them against the gpdk045 DRM
;;               (or the lab's PDK) before trusting a DRC-clean result.
;;
;; Load order in the CIW:
;;   load("fulcrumTech.il") load("fulcrumCcPair.il")
;;   load("fulcrumGuardRing.il") load("fulcrumMatchReport.il")
;;
;; All distances are in microns.  GDS numbers are only used by the offline
;; checker (tools/skill_interp) to stream the result for Magic DRC.

fulcrumTechTable = list(

  list("sky130"
    list(nil
      'grid      0.005
      ;; layer-purpose pairs as used by dbCreateRect, and GDS layer/datatype
      'diff      list("diff" "drawing")    'diffGds    list(65 20)
      'tap       list("tap" "drawing")     'tapGds     list(65 44)
      'poly      list("poly" "drawing")    'polyGds    list(66 20)
      'cont      list("licon1" "drawing")  'contGds    list(66 44)
      'npc       list("npc" "drawing")     'npcGds     list(95 20)
      'li        list("li1" "drawing")     'liGds      list(67 20)
      'lic       list("mcon" "drawing")    'licGds     list(67 44)
      'm1        list("met1" "drawing")    'm1Gds      list(68 20)
      'v1        list("via" "drawing")     'v1Gds      list(68 44)
      'm2        list("met2" "drawing")    'm2Gds      list(69 20)
      'nimp      list("nsdm" "drawing")    'nimpGds    list(93 44)
      'pimp      list("psdm" "drawing")    'pimpGds    list(94 20)
      'nwell     list("nwell" "drawing")   'nwellGds   list(64 20)
      'm1pin     list("met1" "pin")        'm1pinGds   list(68 16)
      'm1label   list("met1" "label")      'm1labelGds list(68 5)
      ;; rules
      'hasLocalInterconnect t
      'contSize        0.17   'contSpace       0.17
      'contDiffEnc     0.06   'contPolyEnc     0.08
      'contGateSpace   0.055  'npcContEnc      0.10
      'licSize         0.17   'licSpace        0.19
      'm1ContEnc       0.06   'm1Width         0.14  'm1Space 0.14
      'v1Size          0.15   'v1Space         0.17
      'm1V1Enc         0.085  'm2V1Enc         0.085 'm2Width 0.14
      'polyEndcap      0.13   'polySpace       0.21
      'sdWidth         0.40   'busGap          0.40  'busHeight 0.37
      'impDiffEnc      0.125  'nwellDiffEnc    0.18
      'tapWidth        0.50   'ringClear       1.30
    )
  )

  list("gpdk045"
    list(nil
      'grid      0.005
      'diff      list("Oxide" "drawing")   'diffGds    list(1 0)
      'tap       list("Oxide" "drawing")   'tapGds     list(1 0)
      'poly      list("Poly" "drawing")    'polyGds    list(5 0)
      'cont      list("Cont" "drawing")    'contGds    list(6 0)
      'npc       nil                       'npcGds     nil
      'li        nil                       'liGds      nil
      'lic       nil                       'licGds     nil
      'm1        list("Metal1" "drawing")  'm1Gds      list(7 0)
      'v1        list("Via1" "drawing")    'v1Gds      list(8 0)
      'm2        list("Metal2" "drawing")  'm2Gds      list(9 0)
      'nimp      list("Nimp" "drawing")    'nimpGds    list(3 0)
      'pimp      list("Pimp" "drawing")    'pimpGds    list(4 0)
      'nwell     list("Nwell" "drawing")   'nwellGds   list(2 0)
      'm1pin     list("Metal1" "pin")      'm1pinGds   list(7 2)
      'm1label   list("Metal1" "drawing")  'm1labelGds list(7 0)
      'hasLocalInterconnect nil
      ;; placeholders -- confirm against the gpdk045 DRM before tape-in style use
      'contSize        0.06   'contSpace       0.08
      'contDiffEnc     0.02   'contPolyEnc     0.02
      'contGateSpace   0.04   'npcContEnc      0.0
      'licSize         0.06   'licSpace        0.08
      'm1ContEnc       0.02   'm1Width         0.06  'm1Space 0.06
      'v1Size          0.07   'v1Space         0.08
      'm1V1Enc         0.02   'm2V1Enc         0.02  'm2Width 0.07
      'polyEndcap      0.10   'polySpace       0.14
      'sdWidth         0.20   'busGap          0.25  'busHeight 0.12
      'impDiffEnc      0.08   'nwellDiffEnc    0.20
      'tapWidth        0.30   'ringClear       0.80
    )
  )
)

procedure(fulcrumTech(techName)
  ;; Return the rule DPL for techName, or error out with the known names.
  let((entry)
    entry = assoc(techName fulcrumTechTable)
    unless(entry
      error("fulcrumTech: unknown technology %L (known: %L)\n"
            techName mapcar(lambda((e) car(e)) fulcrumTechTable))
    )
    cadr(entry)
  )
)

procedure(fulcrumSnap(value grid)
  ;; Snap a coordinate to the manufacturing grid (round half away from zero).
  round(value / grid) * grid
)

procedure(fulcrumBox(x1 y1 x2 y2 grid)
  ;; Build a normalised, grid-snapped bounding box ((llx lly) (urx ury)).
  list(list(fulcrumSnap(min(x1 x2) grid) fulcrumSnap(min(y1 y2) grid))
       list(fulcrumSnap(max(x1 x2) grid) fulcrumSnap(max(y1 y2) grid)))
)

procedure(fulcrumRect(cv tech layerKey x1 y1 x2 y2)
  ;; Draw one rectangle on the layer named by layerKey in the tech DPL.
  ;; Layers a PDK does not have (e.g. li1 in gpdk045) are silently skipped.
  let((lpp)
    lpp = get(tech layerKey)
    when(lpp
      dbCreateRect(cv lpp fulcrumBox(x1 y1 x2 y2 tech->grid))
    )
  )
)

procedure(fulcrumCutArray(cv tech layerKey size space x1 y1 x2 y2)
  ;; Fill the box x1..x2, y1..y2 with as many square cuts as fit, centred.
  ;; Returns the number of cuts drawn.
  let((pitch nx ny ox oy count cx cy)
    pitch = size + space
    nx = max(1 fix((x2 - x1 + space) / pitch))
    ny = max(1 fix((y2 - y1 + space) / pitch))
    ;; snap the array origin first so every cut lands on the grid at exact pitch
    ox = fulcrumSnap((x1 + x2) / 2.0 - (nx * pitch - space) / 2.0 tech->grid)
    oy = fulcrumSnap((y1 + y2) / 2.0 - (ny * pitch - space) / 2.0 tech->grid)
    count = 0
    for(i 0 nx - 1
      for(j 0 ny - 1
        cx = ox + i * pitch
        cy = oy + j * pitch
        fulcrumRect(cv tech layerKey cx cy cx + size cy + size)
        count = count + 1
      )
    )
    count
  )
)

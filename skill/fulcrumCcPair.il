;; fulcrumCcPair.il -- common-centroid differential pair generator + SKILL PCell
;;
;; Draws the matched pair used in the Fulcrum OTA input stage: rows of shared-
;; diffusion fingers whose order is given by a pattern string such as
;; "AABBBBAA/BBAAAABB" (rows separated by "/").  Every pair of adjacent
;; fingers of one device shares its drain, so the source sits between pairs and
;; at both row ends; the generator works the S/D sequence out and refuses
;; patterns that would short a drain of A to a drain of B.
;;
;; Gate routing follows the Fulcrum layout: in row r the device that owns the
;; poly bus above the row is A for even r and B for odd r, so the bus between
;; two rows is shared by the same device (row 0 top = row 1 bottom = A).
;; Dummy fingers (gate on a separate pad, S/D on the source net) close both ends.
;;
;; Entry points
;;   fulcrumCcPairDraw(cv params)      draw into any open layout cellview
;;   fulcrumCcPairCheck(pattern)       centroid / balance report for a pattern
;;   the PCell "fulcrumCcPair" (defined at the end when pcDefinePCell exists)
;;
;; Ref: docs/design.md section "Layout"; same geometry as layout/gen_layout.py.

procedure(fulcrumParseRows(pattern)
  ;; "AABB/BBAA" -> (("A" "A" "B" "B") ("B" "B" "A" "A"))
  let((rows)
    rows = nil
    foreach(rowStr parseString(pattern "/")
      rows = append1(rows parseString(rowStr ""))
    )
    rows
  )
)

procedure(fulcrumSdNets(fingers srcNet drainA drainB)
  ;; Work out the net of each source/drain column for one row.
  ;; fingers: list of "A"/"B"; returns a list of length(fingers)+1 net names.
  let((sd prev drainOf k)
    sd = list(srcNet)
    prev = srcNet
    k = 0
    foreach(f fingers
      drainOf = if(f == "A" drainA drainB)
      cond(
        (prev == srcNet
          prev = drainOf)
        (prev == drainOf
          prev = srcNet)
        (t
          error("fulcrumSdNets: finger %d (%s) would share a drain with the other device; use pairs like AABB\n" k f))
      )
      sd = append1(sd prev)
      k = k + 1
    )
    unless(prev == srcNet
      error("fulcrumSdNets: row must end on the source net (even number of fingers per device run)\n")
    )
    sd
  )
)

procedure(fulcrumCcPairCheck(pattern)
  ;; Return a DPL with the centroid (in finger-pitch units) of each device and
  ;; the finger counts.  A pattern is common-centroid when both offsets are 0.
  let((rows nA nB sxA syA sxB syB r c ncol dx dy)
    rows = fulcrumParseRows(pattern)
    nA = 0  nB = 0  sxA = 0.0  syA = 0.0  sxB = 0.0  syB = 0.0
    r = 0
    foreach(row rows
      ncol = length(row)
      c = 0
      foreach(f row
        if(f == "A" then
          nA = nA + 1  sxA = sxA + c - (ncol - 1) / 2.0  syA = syA + r
        else
          nB = nB + 1  sxB = sxB + c - (ncol - 1) / 2.0  syB = syB + r
        )
        c = c + 1
      )
      r = r + 1
    )
    dx = sxA / nA - sxB / nB
    dy = syA / nA - syB / nB
    list(nil 'nA nA 'nB nB 'dx dx 'dy dy
         'commonCentroid and(abs(dx) < 1e-9 abs(dy) < 1e-9 nA == nB))
  )
)

procedure(fulcrumPin(cv tech netName x1 y1 x2 y2)
  ;; met1 pin shape + terminal + label so LVS and Layout XL see the port.
  let((net fig)
    net = dbMakeNet(cv netName)
    fig = dbCreateRect(cv tech->m1pin fulcrumBox(x1 y1 x2 y2 tech->grid))
    unless(dbFindTermByName(cv netName)
      dbCreateTerm(net netName "inputOutput")
    )
    dbCreatePin(net fig)
    dbCreateLabel(cv tech->m1label list((x1 + x2) / 2.0 (y1 + y2) / 2.0)
                  netName "centerCenter" "R0" "stick" 0.2)
    fig
  )
)

procedure(fulcrumContactColumn(cv tech cx y1 y2 diffContact)
  ;; One S/D (or poly) contact stack centred on x = cx from y1 to y2:
  ;; licon cuts -> li1 strip -> mcon cuts -> met1 strip (li layers skipped
  ;; automatically on PDKs without local interconnect).
  let((cs half ext m1half)
    cs = tech->contSize
    half = cs / 2.0
    ext = tech->contPolyEnc
    fulcrumCutArray(cv tech 'cont cs tech->contSpace cx - half y1 cx + half y2)
    if(tech->hasLocalInterconnect then
      fulcrumRect(cv tech 'li cx - half y1 - ext cx + half y2 + ext)
      fulcrumCutArray(cv tech 'lic tech->licSize tech->licSpace cx - half y1 + 0.06 cx + half y2 - 0.06)
    )
    m1half = max(0.13 half + tech->m1ContEnc)
    fulcrumRect(cv tech 'm1 cx - m1half y1 cx + m1half y2)
    diffContact
  )
)

procedure(fulcrumCcPairDraw(cv params)
  ;; params: DPL with 'tech 'w 'l 'pattern 'nDummy 'devType 'guardRing
  ;;         'netS 'netDA 'netDB 'netGA 'netGB 'netBulk
  ;; Returns a DPL describing what was drawn (used by fulcrumMatchReport).
  let((tech w l rows nDum sdw pitch rowPitch x0 y0 rowIdx nF fingersAll sdNets
       gx sx topDev botDev busY busX1 busX2 diffLayer impLayer xMin xMax yMin yMax
       ringIn tw ringX1 ringX2 gateCount tracks ty netList cxL cxR drawn cs pinSites
       trackInfo busInfoB)
    tech = fulcrumTech(params->tech)
    w = params->w
    l = params->l
    nDum = params->nDummy
    rows = fulcrumParseRows(params->pattern)
    sdw = tech->sdWidth
    pitch = sdw + l
    ;; vertical pitch: diffusion + shared poly bus band (gap + bus + gap)
    rowPitch = w + 2 * tech->busGap + tech->busHeight
    diffLayer = 'diff
    impLayer = if(params->devType == "pmos" 'pimp 'nimp)
    gateCount = 0
    ;; ring box from the widest row (needed up front for the dummy-gate straps)
    let((nFmax rowsW)
      nFmax = 0
      foreach(row rows nFmax = max(nFmax length(row) + 2 * nDum))
      rowsW = nFmax * l + (nFmax + 1) * sdw
      ringIn = tech->ringClear + tech->busGap + tech->busHeight
      tw = tech->tapWidth
      ringX1 = -rowsW / 2.0 - ringIn - tw
      ringX2 = rowsW / 2.0 + ringIn + tw
    )
    xMin = 1e9  xMax = -1e9  yMin = 1e9  yMax = -1e9
    rowIdx = 0
    foreach(row rows
      nF = length(row) + 2 * nDum
      fingersAll = nil
      for(i 1 nDum fingersAll = append1(fingersAll "D"))
      fingersAll = append(fingersAll row)
      for(i 1 nDum fingersAll = append1(fingersAll "D"))
      sdNets = fulcrumSdNets(row params->netS params->netDA params->netDB)
      ;; dummy columns sit on the source net
      for(i 1 nDum sdNets = cons(params->netS append1(sdNets params->netS)))
      x0 = -(nF * l + (nF + 1) * sdw) / 2.0
      y0 = rowIdx * rowPitch
      ;; even rows: A owns the bus above; odd rows: B owns it
      topDev = if(evenp(rowIdx) "A" "B")
      botDev = if(topDev == "A" "B" "A")
      fulcrumRect(cv tech diffLayer x0 y0 x0 + nF * l + (nF + 1) * sdw y0 + w)
      fulcrumRect(cv tech impLayer x0 - tech->impDiffEnc y0 - tech->impDiffEnc
                  x0 + nF * l + (nF + 1) * sdw + tech->impDiffEnc y0 + w + tech->impDiffEnc)
      xMin = min(xMin x0)  xMax = max(xMax x0 + nF * l + (nF + 1) * sdw)
      yMin = min(yMin y0)  yMax = max(yMax y0 + w)
      ;; gates
      for(k 0 nF - 1
        gx = x0 + sdw + k * pitch
        let((f)
          f = nth(k fingersAll)
          cond(
            (f == "D"
              ;; dummy: end cap on the far side, pad + contact inside the bus band on
              ;; the outer side of the array (row 0: below, other rows: above), outside
              ;; the span of the owning device's bus
              let((padY padH half)
                padH = tech->busHeight
                padY = if(rowIdx == 0 y0 - tech->busGap - padH y0 + w + tech->busGap)
                half = max(l 0.37) / 2.0
                if(rowIdx == 0 then
                  fulcrumRect(cv tech 'poly gx padY gx + l y0 + w + tech->polyEndcap)
                else
                  fulcrumRect(cv tech 'poly gx y0 - tech->polyEndcap gx + l padY + padH)
                )
                fulcrumRect(cv tech 'poly gx + l / 2.0 - half padY gx + l / 2.0 + half padY + padH)
                fulcrumCutArray(cv tech 'cont tech->contSize tech->contSpace
                                gx + l / 2.0 - 0.085 padY + 0.1 gx + l / 2.0 + 0.085 padY + 0.27)
                fulcrumRect(cv tech 'npc gx + l / 2.0 - half padY gx + l / 2.0 + half padY + padH)
                fulcrumRect(cv tech 'li gx + l / 2.0 - 0.085 padY + 0.02 gx + l / 2.0 + 0.085 padY + 0.35)
                ;; li strap from the pad to the guard ring (ties the dummy gate to bulk)
                when(params->guardRing
                  if(gx < 0 then
                    fulcrumRect(cv tech 'li ringX1 + 0.1 padY + 0.1 gx + l / 2.0 padY + 0.27)
                  else
                    fulcrumRect(cv tech 'li gx + l / 2.0 padY + 0.1 ringX2 - 0.1 padY + 0.27)
                  )
                )
              )
            )
            (f == topDev
              fulcrumRect(cv tech 'poly gx y0 - tech->polyEndcap gx + l y0 + w + tech->busGap + tech->busHeight)
              gateCount = gateCount + 1
            )
            (t
              fulcrumRect(cv tech 'poly gx y0 - tech->busGap - tech->busHeight gx + l y0 + w + tech->polyEndcap)
              gateCount = gateCount + 1
            )
          )
        )
      )
      ;; poly buses: span from the first to the last finger of the owning device
      foreach(side list("top" "bot")
        let((dev ks)
          dev = if(side == "top" topDev botDev)
          ks = nil
          for(k 0 nF - 1 when(nth(k fingersAll) == dev ks = append1(ks k)))
          when(ks
            busX1 = x0 + sdw + car(ks) * pitch
            busX2 = x0 + sdw + car(last(ks)) * pitch + l
            busY = if(side == "top" y0 + w + tech->busGap y0 - tech->busGap - tech->busHeight)
            fulcrumRect(cv tech 'poly busX1 busY busX2 busY + tech->busHeight)
            when(and(dev == "B" or(side == "top" rowIdx == 0))
              busInfoB = cons(list(busY + 0.1 + tech->contSize / 2.0 busX2) busInfoB)
            )
            ;; the bottom bus of rows above row 0 is the bus row r-1 already contacted:
            ;; extend its poly only, so the cut arrays are not drawn twice (misaligned)
            when(or(side == "top" rowIdx == 0)
            cs = tech->contSize
            fulcrumCutArray(cv tech 'cont cs tech->contSpace busX1 + 0.1 busY + 0.1 busX2 - 0.1 busY + 0.1 + cs)
            fulcrumRect(cv tech 'npc busX1 busY - 0.0 busX2 busY + tech->busHeight)
            fulcrumRect(cv tech 'li busX1 + 0.02 busY + 0.1 busX2 - 0.02 busY + 0.1 + cs)
            fulcrumCutArray(cv tech 'lic tech->licSize tech->licSpace busX1 + 0.1 busY + 0.1 busX2 - 0.1 busY + 0.1 + cs)
            fulcrumRect(cv tech 'm1 busX1 + 0.04 busY + 0.04 busX2 - 0.04 busY + 0.1 + cs + 0.06)
            when(rowIdx == 0
              pinSites = cons(list(if(dev == "A" params->netGA params->netGB)
                                   list(busX1 + 0.1 busY + 0.1 busX1 + 0.3 busY + 0.27))
                              pinSites)
            )
            )
          )
        )
      )
      ;; source/drain contact columns
      for(k 0 nF
        sx = x0 + sdw / 2.0 + k * pitch
        fulcrumContactColumn(cv tech sx y0 + tech->contDiffEnc y0 + w - tech->contDiffEnc t)
        ;; first column of each net in row 0 carries that net's pin
        when(and(rowIdx == 0 !assoc(nth(k sdNets) pinSites))
          pinSites = cons(list(nth(k sdNets) list(sx - 0.1 y0 + 0.3 sx + 0.1 y0 + 0.5)) pinSites)
        )
      )
      ;; met2 tracks inside the row, one per net, with via1 onto matching columns
      netList = list(params->netS params->netDA params->netDB)
      let((ti span)
        ti = 0
        span = (w - 0.3) / length(netList)
        foreach(net netList
          ty = y0 + 0.15 + span * (ti + 0.5)
          cxL = nil  cxR = nil
          for(k 0 nF
            when(nth(k sdNets) == net
              sx = x0 + sdw / 2.0 + k * pitch
              cxL = if(cxL min(cxL sx) sx)
              cxR = if(cxR max(cxR sx) sx)
              fulcrumRect(cv tech 'v1 sx - tech->v1Size / 2.0 ty - tech->v1Size / 2.0
                          sx + tech->v1Size / 2.0 ty + tech->v1Size / 2.0)
            )
          )
          when(cxL
            fulcrumRect(cv tech 'm2 cxL - 0.16 ty - 0.13 cxR + 0.16 ty + 0.13)
            trackInfo = cons(list(net ty cxL cxR) trackInfo)
          )
          ti = ti + 1
        )
      )
      rowIdx = rowIdx + 1
    )
    ;; row-to-row straps (met1, outside the rows): S and DA on the left, GB and DB
    ;; on the right.  met2 tracks run out to their strap and drop a via1.
    when(length(rows) > 1
      let((strapX lo hi)
        foreach(spec list(list(params->netS xMin - 0.6) list(params->netDA xMin - 1.2)
                          list(params->netDB xMax + 1.2))
          strapX = cadr(spec)
          lo = 1e9  hi = -1e9
          foreach(tr trackInfo
            when(car(tr) == car(spec)
              ty = cadr(tr)
              fulcrumRect(cv tech 'm2 min(strapX nth(2 tr)) - 0.16 ty - 0.13
                          max(strapX nth(3 tr)) + 0.16 ty + 0.13)
              fulcrumRect(cv tech 'v1 strapX - tech->v1Size / 2.0 ty - tech->v1Size / 2.0
                          strapX + tech->v1Size / 2.0 ty + tech->v1Size / 2.0)
              lo = min(lo ty)  hi = max(hi ty)
            )
          )
          fulcrumRect(cv tech 'm1 strapX - 0.13 lo - 0.16 strapX + 0.13 hi + 0.16)
        )
        ;; gate B: extend each B bus met1 to an inner strap on the right
        strapX = xMax + 0.6
        lo = 1e9  hi = -1e9
        foreach(bi busInfoB
          fulcrumRect(cv tech 'm1 cadr(bi) - 0.3 car(bi) - 0.145 strapX + 0.13 car(bi) + 0.145)
          lo = min(lo car(bi))  hi = max(hi car(bi))
        )
        fulcrumRect(cv tech 'm1 strapX - 0.13 lo - 0.145 strapX + 0.13 hi + 0.145)
      )
    )
    ;; optional guard ring (tap) around everything, plus the n-well for PMOS
    if(params->guardRing then
      fulcrumGuardRingBox(cv tech ringX1 yMin - ringIn - tw ringX2 yMax + ringIn + tw
                          if(params->devType == "pmos" "n" "p"))
      ;; bulk pin on the bottom side of the ring's met1
      pinSites = cons(list(params->netBulk
                           list(-0.1 yMin - ringIn - tw / 2.0 - 0.08 0.1 yMin - ringIn - tw / 2.0 + 0.08))
                      pinSites)
    else
      when(params->devType == "pmos"
        fulcrumRect(cv tech 'nwell xMin - tech->nwellDiffEnc yMin - tech->nwellDiffEnc
                    xMax + tech->nwellDiffEnc yMax + tech->nwellDiffEnc)
      )
    )
    ;; pins (met1 pin purpose + terminal + label) for LVS / Layout XL
    foreach(ps pinSites
      let((b)
        b = cadr(ps)
        fulcrumPin(cv tech car(ps) nth(0 b) nth(1 b) nth(2 b) nth(3 b))
      )
    )
    drawn = list(nil 'rows length(rows) 'gates gateCount
                 'bBox list(list(xMin yMin) list(xMax yMax))
                 'centroid fulcrumCcPairCheck(params->pattern))
    drawn
  )
)

;; ---------------------------------------------------------------------------
;; SKILL PCell wrapper.  In Virtuoso:
;;   load("fulcrumCcPair.il")
;;   fulcrumCcPairDefine("myLib")      ; compiles the PCell master into myLib
;; then place myLib/fulcrumCcPair/layout and edit its parameters in the
;; property form.  Layer names come from fulcrumTech(techName).
procedure(fulcrumCcPairDefine(libName)
  pcDefinePCell(
    list(ddGetObj(libName) "fulcrumCcPair" "layout")
    (
      (techName   "sky130")
      (fingerW    2.0)
      (fingerL    1.0)
      (pattern    "AABBBBAA/BBAAAABB")
      (nDummy     1)
      (devType    "nmos")
      (guardRing  t)
    )
    let((cv)
      cv = pcCellView
      fulcrumCcPairDraw(cv list(nil 'tech techName 'w fingerW 'l fingerL
                                 'pattern pattern 'nDummy nDummy 'devType devType
                                 'guardRing guardRing
                                 'netS "S" 'netDA "DA" 'netDB "DB"
                                 'netGA "GA" 'netGB "GB" 'netBulk "B"))
    )
  )
)

;; fulcrumMatchReport.il -- matching audit for an open layout
;;
;;   fulcrumMatchReport(cv groups @optional (fileName nil) (tol 0.01))
;;
;; groups is a list of matched sets, each a list of device names, e.g.
;;   list(list("M1" "M2") list("M3" "M4") list("M5" "M8"))
;; Every instance whose name is the device name, or the device name followed by
;; a separator and an index (M1_3, M1.3, |M1<3>, M1:3), counts as one finger or
;; unit of that device.  For each set the report gives
;;   * unit count and total area per device,
;;   * the area-weighted centroid of each device and the offset between them
;;     (a common-centroid set has offset 0 within tol microns),
;;   * the orientation mix per device (matched devices should have the same mix),
;;   * PASS / CHECK for the set.
;; It returns a list of (groupIndex pass dx dy) so it can be used in regressions.
;;
;; In Virtuoso: fulcrumMatchReport(geGetEditCellView()
;;                                  list(list("M1" "M2")) "./match.rpt")

procedure(fulcrumDeviceOf(instName devNames)
  ;; Map an instance name to the device it belongs to, or nil.
  let((found base)
    found = nil
    base = instName
    ;; strip a leading "|" that Layout XL adds to instance names
    when(substring(base 1 1) == "|" base = substring(base 2 strlen(base) - 1))
    foreach(d devNames
      when(and(!found
               or(base == d
                  rexMatchp(strcat("^" d "[_.:<]") base)))
        found = d
      )
    )
    found
  )
)

procedure(fulcrumMatchReport(cv groups @optional (fileName nil) (tol 0.01))
  let((port results gi stats dev bb cx cy area entry pass dx dy c0 c1 orients line)
    port = if(fileName outfile(fileName) poport)
    unless(port error("fulcrumMatchReport: cannot open %s\n" fileName))
    fprintf(port "Fulcrum matching report for %s/%s/%s\n"
            cv~>libName cv~>cellName cv~>viewName)
    fprintf(port "tolerance %.4f um\n\n" tol)
    results = nil
    gi = 0
    foreach(group groups
      ;; stats: assoc list device -> (n area sumX sumY orientList)
      stats = nil
      foreach(d group stats = append1(stats list(d 0 0.0 0.0 0.0 nil)))
      foreach(inst cv~>instances
        dev = fulcrumDeviceOf(inst~>name group)
        when(dev
          bb = inst~>bBox
          cx = (caar(bb) + caadr(bb)) / 2.0
          cy = (cadar(bb) + cadadr(bb)) / 2.0
          area = (caadr(bb) - caar(bb)) * (cadadr(bb) - cadar(bb))
          entry = assoc(dev stats)
          stats = remove(entry stats)
          stats = append1(stats list(dev
                                     nth(1 entry) + 1
                                     nth(2 entry) + area
                                     nth(3 entry) + area * cx
                                     nth(4 entry) + area * cy
                                     cons(inst~>orient nth(5 entry))))
        )
      )
      fprintf(port "Group %d: %L\n" gi group)
      pass = t
      c0 = nil
      dx = 0.0  dy = 0.0
      foreach(d group
        entry = assoc(d stats)
        if(nth(1 entry) == 0 then
          fprintf(port "  %-6s  no instances found\n" d)
          pass = nil
        else
          cx = nth(3 entry) / nth(2 entry)
          cy = nth(4 entry) / nth(2 entry)
          orients = fulcrumCountOrients(nth(5 entry))
          fprintf(port "  %-6s  units %3d  area %9.3f um2  centroid (%9.4f, %9.4f)  orient %L\n"
                  d nth(1 entry) nth(2 entry) cx cy orients)
          if(c0 then
            dx = max(abs(dx) abs(cx - car(c0)))
            dy = max(abs(dy) abs(cy - cadr(c0)))
          else
            c0 = list(cx cy)
          )
        )
      )
      when(or(abs(dx) > tol abs(dy) > tol) pass = nil)
      fprintf(port "  centroid offset: dx %.4f um  dy %.4f um  -> %s\n\n"
              dx dy if(pass "PASS" "CHECK"))
      results = append1(results list(gi pass dx dy))
      gi = gi + 1
    )
    when(fileName close(port))
    results
  )
)

procedure(fulcrumCountOrients(orientList)
  ;; ("R0" "MY" "R0") -> (("MY" 1) ("R0" 2)) sorted by name
  let((counts e)
    counts = nil
    foreach(o orientList
      e = assoc(o counts)
      if(e then
        counts = cons(list(o cadr(e) + 1) remove(e counts))
      else
        counts = cons(list(o 1) counts)
      )
    )
    sort(counts lambda((a b) alphalessp(car(a) car(b))))
  )
)

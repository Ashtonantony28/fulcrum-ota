load fulcrum_ota
select top cell
drc style drc(full)
drc check
drc catchup
set n [drc listall count total]
puts "DRC_TOTAL $n"
set f [open drc_report.txt w]
foreach {why boxes} [drc listall why] { puts $f "$why : [llength $boxes]"; foreach b [lrange $boxes 0 3] { puts $f "    $b" } }
close $f
quit -noprompt

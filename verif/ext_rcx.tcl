load fulcrum_ota
select top cell
extract do resistance
extract do coupling
extract do capacitance
extract all
ext2sim labels on
ext2sim
extresist tolerance 10
extresist all
ext2spice lvs
ext2spice cthresh 0
ext2spice extresist on
ext2spice -o fulcrum_ota_rcx.spice
puts EXT_RCX_OK
quit -noprompt

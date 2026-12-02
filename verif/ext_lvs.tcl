load fulcrum_ota
select top cell
extract do local
extract all
ext2spice lvs
ext2spice -o fulcrum_ota_lvs.spice
puts EXT_LVS_OK
quit -noprompt

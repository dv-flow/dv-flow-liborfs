# sky130hd tapcell for designs with sky130ram macros: rows stop 10 um from
# each macro, matching the 10 um halo of the macro power grid (sram_pdn.tcl).
tapcell \
  -distance 14 \
  -tapcell_master "$::env(TAP_CELL_NAME)" \
  -halo_width_x 10 \
  -halo_width_y 10

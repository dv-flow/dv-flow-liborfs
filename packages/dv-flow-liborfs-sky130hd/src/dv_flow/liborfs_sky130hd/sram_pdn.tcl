# sky130hd PDN for designs with OpenRAM sky130ram macros.
# The platform pdn.tcl, plus: the macros' vdd/gnd pins (met3 only) joined to
# VDD/VSS, and met4 stripes over each macro dropping onto those pins.
# The 10 um halo needs rows cut 10 um from the macro (sram_tapcell.tcl): with
# core met4 stripes closer, pdngen extends macro met3 pads onto them (shorts).
# Macro stripes are 1.6 um wide: at 0.48 they only partly cover the 0.49 um
# pads, pdngen drops no via (PDN-0110), and the macro hangs on its edge pads.
add_global_connection -net {VDD} -inst_pattern {.*} -pin_pattern {^VDD$} -power
add_global_connection -net {VDD} -inst_pattern {.*} -pin_pattern {VPWR}
add_global_connection -net {VDD} -inst_pattern {.*} -pin_pattern {VPB}
add_global_connection -net {VDD} -inst_pattern {.*} -pin_pattern {^vdd$}
add_global_connection -net {VSS} -inst_pattern {.*} -pin_pattern {^VSS$} -ground
add_global_connection -net {VSS} -inst_pattern {.*} -pin_pattern {VGND}
add_global_connection -net {VSS} -inst_pattern {.*} -pin_pattern {VNB}
add_global_connection -net {VSS} -inst_pattern {.*} -pin_pattern {^gnd$}
global_connect

set_voltage_domain -name {CORE} -power {VDD} -ground {VSS}

define_pdn_grid -name {grid} -voltage_domains {CORE} -pins {met5}
add_pdn_stripe -grid {grid} -layer {met1} -width {0.48} -pitch {5.44} -offset {0} -followpins
add_pdn_stripe -grid {grid} -layer {met4} -width {1.600} -pitch {27.140} -offset {13.570}
add_pdn_stripe -grid {grid} -layer {met5} -width {1.600} -pitch {27.200} -offset {13.600}
add_pdn_connect -grid {grid} -layers {met1 met4}
add_pdn_connect -grid {grid} -layers {met4 met5}

define_pdn_grid -name {sram_grid} -voltage_domains {CORE} -macro -cells {sky130_sram_.*} \
  -halo {10 10 10 10}
add_pdn_stripe -grid {sram_grid} -layer {met4} -width {1.600} -pitch {13.570} -offset {6.785}
add_pdn_connect -grid {sram_grid} -layers {met3 met4}
add_pdn_connect -grid {sram_grid} -layers {met4 met5}

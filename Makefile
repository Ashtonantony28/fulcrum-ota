# Fulcrum OTA -- open-source flow (SKY130).  Cadence steps: docs/cadence-lab-guide.md
PDK_ROOT ?= /root/pdk
MAGIC    ?= $(HOME)/eda/bin/magic
NETGEN   ?= $(HOME)/eda/bin/netgen
RC       := $(PDK_ROOT)/sky130A/libs.tech/magic/sky130A.magicrc
L        := layout/out
export PDK_ROOT

.PHONY: all check-tools sizing sim-op sim-all layout drc lvs rcx sim-post skill-check plots report clean

all: layout drc lvs rcx sim-all sim-post skill-check plots

check-tools:
	@ngspice --version | head -2 | tail -1
	@$(MAGIC) --version
	@echo "netgen: $(NETGEN)"; test -x $(NETGEN)
	@test -f $(PDK_ROOT)/sky130A/libs.tech/combined/sky130.lib.spice && echo "SKY130 PDK OK"

sizing:
	python3 sizing/gmid_sweep.py

sim-op:
	python3 sim/run.py typ

sim-all:
	python3 sim/run.py typ && python3 sim/run.py corners && python3 sim/run.py mc -n 200 && python3 sim/run.py check

layout:
	python3 layout/gen_layout.py
	cd $(L) && $(MAGIC) -dnull -noconsole -rcfile $(RC) build.tcl < /dev/null | grep BUILD_OK

drc: layout
	cd $(L) && (echo "source build.tcl"; cat ../../verif/drc.tcl) > run_drc.tcl && \
	  $(MAGIC) -dnull -noconsole -rcfile $(RC) run_drc.tcl < /dev/null | grep DRC_TOTAL | tee drc_total.txt
	@grep -q "DRC_TOTAL 0" $(L)/drc_total.txt

lvs: layout
	cd $(L) && $(MAGIC) -dnull -noconsole -rcfile $(RC) ../../verif/ext_lvs.tcl < /dev/null | grep EXT_LVS_OK
	cd $(L) && $(NETGEN) -batch lvs "fulcrum_ota_lvs.spice fulcrum_ota" "../../spice/fulcrum_ota.spice fulcrum_ota" \
	  $(PDK_ROOT)/sky130A/libs.tech/netgen/sky130A_setup.tcl lvs_report.txt | tee netgen.log | tail -3
	@grep -q "Circuits match uniquely" $(L)/netgen.log

rcx: layout
	cd $(L) && $(MAGIC) -dnull -noconsole -rcfile $(RC) ../../verif/ext_rcx.tcl < /dev/null | grep EXT_RCX_OK

sim-post: rcx
	python3 sim/run.py typ --netlist post && python3 sim/run.py corners --netlist post && \
	python3 sim/run.py mc --netlist post -n 200 && python3 sim/run.py check --netlist post

skill-check:
	python3 -m pytest -q tools/skill_interp
	python3 tools/skill_interp/check_skill.py

plots:
	python3 sim/run.py plots
	python3 docs/scripts/draw_schematic.py
	cd $(L) && QT_QPA_PLATFORM=offscreen klayout -zz -r ../../docs/scripts/render_gds.py -rd gds=fulcrum_ota.gds -rd out=../../images/layout_full.png
	cd $(L) && QT_QPA_PLATFORM=offscreen klayout -zz -r ../../docs/scripts/render_gds.py -rd gds=fulcrum_ota.gds -rd out=../../images/layout_input_pair.png -rd box=-9.5,15.2,9.5,24.4 -rd h=1160

report: plots
	@cat results/pre_check.md results/post_check.md

clean:
	rm -rf $(L)/*.ext $(L)/*.mag $(L)/*.gds $(L)/*.spice results/skill

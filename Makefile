.PHONY: build dashboard-install dashboard-replay

BUILD_DIR ?= build

build:
	cmake -S . -B "$(BUILD_DIR)"
	cmake --build "$(BUILD_DIR)" --config Release

dashboard-install:
	cd dashboard/web && npm ci

dashboard-replay: build
	@if [ ! -d dashboard/web/node_modules ]; then $(MAKE) dashboard-install; fi
	@bash -c ' \
	  set -euo pipefail; \
	  SIM_BIN=""; \
	  for cand in "$(BUILD_DIR)/bg_sim_cli" "$(BUILD_DIR)/Release/bg_sim_cli" "$(BUILD_DIR)/Debug/bg_sim_cli"; do \
	    if [ -x "$$cand" ]; then SIM_BIN="$$cand"; break; fi; \
	  done; \
	  if [ -z "$$SIM_BIN" ]; then echo "bg_sim_cli not found under $(BUILD_DIR)" >&2; exit 1; fi; \
	  uv run --with numpy python dashboard/gen_replay_csvs.py --sim-cli "$$SIM_BIN" --out-dir "$(BUILD_DIR)/replay"; \
	  uv run --with-requirements dashboard/requirements.txt python dashboard/bridge.py \
	    --replay-qnx "$(BUILD_DIR)/replay/qnx.csv" \
	    --replay-linux "$(BUILD_DIR)/replay/linux.csv" & \
	  BRIDGE_PID=$$!; \
	  npm --prefix dashboard/web run dev -- --host 127.0.0.1 --port 5173 & \
	  VITE_PID=$$!; \
	  cleanup() { kill "$$BRIDGE_PID" "$$VITE_PID" 2>/dev/null || true; }; \
	  trap cleanup EXIT INT TERM; \
	  while kill -0 "$$BRIDGE_PID" 2>/dev/null && kill -0 "$$VITE_PID" 2>/dev/null; do \
	    sleep 0.2; \
	  done; \
	  if ! kill -0 "$$BRIDGE_PID" 2>/dev/null; then \
	    wait "$$BRIDGE_PID" || rc=$$?; \
	    exit "$${rc:-1}"; \
	  fi; \
	  wait "$$VITE_PID" \
	'

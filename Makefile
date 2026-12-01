.PHONY: build dashboard-install dashboard-replay

BUILD_DIR ?= build

build:
	cmake -S . -B "$(BUILD_DIR)"
	cmake --build "$(BUILD_DIR)"

dashboard-install:
	cd dashboard/web && npm ci

dashboard-replay: build
	@if [ ! -d dashboard/web/node_modules ]; then $(MAKE) dashboard-install; fi
	@bash -c ' \
	  set -euo pipefail; \
	  SIM_BIN="$(BUILD_DIR)/bg_sim_cli"; \
	  if [ ! -x "$$SIM_BIN" ] && [ -x "$(BUILD_DIR)/Release/bg_sim_cli" ]; then SIM_BIN="$(BUILD_DIR)/Release/bg_sim_cli"; fi; \
	  if [ ! -x "$$SIM_BIN" ]; then echo "bg_sim_cli not found under $(BUILD_DIR)" >&2; exit 1; fi; \
	  uv run --with numpy python dashboard/gen_replay_csvs.py --sim-cli "$$SIM_BIN" --out-dir "$(BUILD_DIR)/replay"; \
	  uv run --with-requirements dashboard/requirements.txt python dashboard/bridge.py \
	    --replay-qnx "$(BUILD_DIR)/replay/qnx.csv" \
	    --replay-linux "$(BUILD_DIR)/replay/linux.csv" & \
	  BRIDGE_PID=$$!; \
	  trap "kill $$BRIDGE_PID 2>/dev/null || true" EXIT INT TERM; \
	  sleep 0.5; \
	  if ! kill -0 "$$BRIDGE_PID" 2>/dev/null; then wait "$$BRIDGE_PID"; exit 1; fi; \
	  npm --prefix dashboard/web run dev -- --host 127.0.0.1 --port 5173 \
	'

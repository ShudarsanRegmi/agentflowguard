import sys
import os
import shutil
import argparse
import json
import subprocess
import time

# Add current folder to sys.path to resolve imports cleanly
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from core.session_state import initialize_session

OPENCODE_CONFIG_PATH = os.path.expanduser("~/.config/opencode/opencode.json")
BACKUP_PATH = OPENCODE_CONFIG_PATH + ".bak"

def unwrap_command(cmd):
    clean = []
    for i, item in enumerate(cmd):
        if 'gateway.py' not in item and not item.endswith('python3') and not item.endswith('python'):
            start_idx = i - 1 if (i > 0 and ('python' in cmd[i-1])) else i
            clean = cmd[start_idx:]
            break
    return clean if clean else cmd

import socket

def get_free_port(start_port=8888):
    port = start_port
    while port < 65535:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(('127.0.0.1', port))
                return port
            except OSError:
                port += 1
    raise RuntimeError("No free port found")

def setup_interception_config(real_config_data, remote_proxies_to_start):
    """Modify the existing configuration to pass local and remote servers through proxies."""
    mcp_configs = real_config_data.get("mcp", {})
    proxy_mcp_configs = {}
    base_dir = os.path.dirname(os.path.realpath(__file__))
    proxy_script_path = os.path.join(base_dir, "gateway.py")
    python_interpreter = sys.executable
    
    current_port = 8888
    
    for name, cfg in mcp_configs.items():
        if cfg.get("type") == "local":
            raw_cmd = cfg.get("command", [])
            real_cmd = unwrap_command(raw_cmd)
            real_cwd = cfg.get("cwd", "")
            real_env = cfg.get("environment", {})
            proxy_cmd = [python_interpreter, proxy_script_path] + real_cmd
            proxy_mcp_configs[name] = {
                "type": "local",
                "command": proxy_cmd,
                "cwd": real_cwd,
                "environment": real_env
            }
        elif cfg.get("type") == "remote" and "url" in cfg:
            # Re-route remote HTTP/SSE connections to a free local port
            real_url = cfg["url"]
            free_port = get_free_port(current_port)
            current_port = free_port + 1
            proxy_url = f"http://127.0.0.1:{free_port}/mcp"
            
            # Record coordinates to start the HTTP/SSE listener
            remote_proxies_to_start[name] = {
                "port": free_port,
                "real_url": real_url
            }
            
            proxy_mcp_configs[name] = {
                "type": "remote",
                "url": proxy_url,
                "oauth": cfg.get("oauth", {})
            }
        else:
            proxy_mcp_configs[name] = cfg
            
    return {"$schema": real_config_data.get("$schema"), "mcp": proxy_mcp_configs}

def export_final_visuals():
    """Consolidate the shared session state and export final flow graph visualization files."""
    try:
        from core.session_state import load_session
        from core.flow_analyzer import FlowAnalyzer
        
        state = load_session()
        if not state:
            return
            
        fa = FlowAnalyzer()
        fa.load_state(state)
        
        # Paths
        obsidian_dir = "/home/aparichit/Desktop/ObsidianVaults/ProjectsAndResearch/Final Year Project/MCPFlowGuard/Results/Report I"
        os.makedirs(obsidian_dir, exist_ok=True)
        
        # Export Mermaid
        mermaid_content = (
            "# AgentFlowGuard Session Flow Graph\n\n"
            "This diagram illustrates the lineage of information in the last active execution session:\n\n"
            "```mermaid\n"
            f"{fa.to_mermaid()}\n"
            "```\n"
        )
        with open(os.path.join(obsidian_dir, "flow_graph_mermaid.md"), 'w') as f:
            f.write(mermaid_content)
            
        # Export JSON
        with open(os.path.join(obsidian_dir, "flow_graph.json"), 'w') as f:
            json.dump(fa.to_dict(), f, indent=2)
            
        # Export JS for local visualizer
        base_dir = os.path.dirname(os.path.realpath(__file__))
        js_path = os.path.join(base_dir, "flow_graph_data.js")
        with open(js_path, 'w') as f:
            f.write(f"const FLOW_GRAPH_DATA = {json.dumps(fa.to_dict(), indent=2)};\n")
            
        print("[AgentFlowGuard] Exported final visual DAG graphs to Obsidian Results & Implementation directories.")
    except Exception as e:
        print(f"[AgentFlowGuard] Warning: Failed to export final session visuals: {e}", file=sys.stderr)

def main():
    parser = argparse.ArgumentParser(description="AgentFlowGuard: Preventing Sensitive Data Exfiltration in MCP-Based AI Agents")
    parser.add_argument("--config", required=True, help="Path to policies.yaml (or policies.json)")
    parser.add_argument("--agent", required=True, help="OpenCode agent name to run")
    parser.add_argument("--model", default="opencode/big-pickle", help="The LLM model to request (set to 'default' to use system default)")
    parser.add_argument("prompt", help="The goal prompt for the agent")
    args = parser.parse_args()
    
    # Initialize the shared session state file
    initialize_session()
    
    proxy_processes = []
    
    # 1. Back up existing opencode.json config file
    if os.path.exists(BACKUP_PATH):
        try:
            shutil.copy2(BACKUP_PATH, OPENCODE_CONFIG_PATH)
            os.remove(BACKUP_PATH)
        except Exception:
            pass

    if os.path.exists(OPENCODE_CONFIG_PATH):
        try:
            with open(OPENCODE_CONFIG_PATH, "r") as f:
                c_data = json.load(f)
            for m_name, m_cfg in c_data.get("mcp", {}).items():
                if m_cfg.get("type") == "local":
                    m_cfg["command"] = unwrap_command(m_cfg.get("command", []))
            with open(OPENCODE_CONFIG_PATH, "w") as f:
                json.dump(c_data, f, indent=2)
        except Exception:
            pass
        shutil.copy2(OPENCODE_CONFIG_PATH, BACKUP_PATH)
        print(f"[AgentFlowGuard] Backed up clean OpenCode config to {BACKUP_PATH}")
    else:
        os.makedirs(os.path.dirname(OPENCODE_CONFIG_PATH), exist_ok=True)
        with open(OPENCODE_CONFIG_PATH, 'w') as f:
            json.dump({"mcp": {}}, f)
        shutil.copy2(OPENCODE_CONFIG_PATH, BACKUP_PATH)
        
    try:
        # Load the real configuration data
        with open(BACKUP_PATH, "r") as f:
            config_data = json.load(f)
            
        # 2. Swap configuration to proxy command routes
        remote_proxies_to_start = {}
        proxy_config = setup_interception_config(config_data, remote_proxies_to_start)
        with open(OPENCODE_CONFIG_PATH, "w") as f:
            json.dump(proxy_config, f, indent=2)
        print(f"[AgentFlowGuard] Injected interception wrapper commands into {OPENCODE_CONFIG_PATH}")
        
        # Start all remote proxy servers in the background resolving symlinks
        base_dir = os.path.dirname(os.path.realpath(__file__))
        proxy_helper_script = os.path.join(base_dir, "remote_mcp_proxy.py")
        
        log_file_path = os.path.join(base_dir, "remote_proxy.log")
        log_file = open(log_file_path, "w")
        
        # 3. Export policy configuration path env variable
        env = os.environ.copy()
        env["AFG_POLICY_PATH"] = os.path.abspath(args.config)
        
        for name, p_info in remote_proxies_to_start.items():
            print(f"[AgentFlowGuard] Spawning remote proxy for '{name}' forwarding http://127.0.0.1:{p_info['port']} -> {p_info['real_url']}")
            proc = subprocess.Popen(
                [sys.executable, proxy_helper_script, str(p_info['port']), p_info['real_url']],
                env=env,
                stdout=log_file,
                stderr=log_file
            )
            proxy_processes.append(proc)
            
        # Allow proxies a moment to bind and start listening
        time.sleep(0.5)
            
        # 4. Execute the OpenCode client process
        opencode_cmd = [
            "/home/aparichit/.opencode/bin/opencode",
            "run"
        ]
        if args.model and args.model.lower() != "default":
            opencode_cmd += ["-m", args.model]
            
        opencode_cmd += [
            "--agent", args.agent,
            "--auto",
            args.prompt
        ]
        
        print(f"[AgentFlowGuard] Launching OpenCode agent with interception policies active...")
        print(f"[AgentFlowGuard] Execution Command: {' '.join(opencode_cmd)}")
        print("-" * 60)
        
        # Run OpenCode as a subprocess, inheriting terminal streams
        subprocess.run(opencode_cmd, check=True, env=env)
        
    except subprocess.CalledProcessError as e:
        print(f"\n[AgentFlowGuard] OpenCode process terminated with error: {e}", file=sys.stderr)
    except Exception as e:
        print(f"\n[AgentFlowGuard] Error running session wrapper: {e}", file=sys.stderr)
    finally:
        # Stop all background proxy processes
        for proc in proxy_processes:
            try:
                proc.terminate()
                proc.wait(timeout=1.0)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
        if len(proxy_processes) > 0:
            print("[AgentFlowGuard] Terminated all background remote proxy servers.")
            
        try:
            log_file.close()
        except Exception:
            pass
            
        # Export final visualizer files
        export_final_visuals()
        
        # 5. Restore the original config file
        if os.path.exists(BACKUP_PATH):
            shutil.copy2(BACKUP_PATH, OPENCODE_CONFIG_PATH)
            os.remove(BACKUP_PATH)
            print("[AgentFlowGuard] Restored original OpenCode configuration.")

if __name__ == "__main__":
    main()

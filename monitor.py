import time
import wandb
import pynvml
import psutil

# --- W&B Configuration ---
WANDB_PROJECT = "h200-cluster-monitoring"  # Update this to your desired project name
WANDB_ENTITY  = "ssaral-india"

def monitor_gpus_with_processes(interval=300):
    # Initialize NVML
    pynvml.nvmlInit()
    device_count = pynvml.nvmlDeviceGetCount()
    
    # Initialize W&B with Entity and Project
    wandb.init(
        project=WANDB_PROJECT, 
        entity=WANDB_ENTITY,
        name="gpu-health-and-jobs"
    )

    print(f"Monitoring {device_count} H200 GPUs for {WANDB_ENTITY}/{WANDB_PROJECT}.")
    print("Press Ctrl+C to stop.")
    print("-" * 60)

    try:
        while True:
            metrics = {}
            console_output = [f"--- Time: {time.strftime('%H:%M:%S')} ---"]

            for i in range(device_count):
                handle = pynvml.nvmlDeviceGetHandleByIndex(i)
                prefix = f"GPU_{i}"
                
                # Hardware Metrics
                util = pynvml.nvmlDeviceGetUtilizationRates(handle)
                mem = pynvml.nvmlDeviceGetMemoryInfo(handle)
                power = pynvml.nvmlDeviceGetPowerUsage(handle) / 1000.0 
                temp = pynvml.nvmlDeviceGetTemperature(handle, pynvml.NVML_TEMPERATURE_GPU)
                
                metrics.update({
                    f"{prefix}/Utilization_pct": util.gpu,
                    f"{prefix}/Memory_Used_GB": mem.used / (1024**3),
                    f"{prefix}/Power_Usage_W": power,
                    f"{prefix}/Temp_C": temp
                })

                # Process Metrics
                processes = pynvml.nvmlDeviceGetComputeRunningProcesses(handle)
                metrics[f"{prefix}/Active_Processes"] = len(processes)
                
                if processes:
                    # Find the process using the most VRAM on this GPU
                    top_proc = max(processes, key=lambda p: p.usedGpuMemory)
                    metrics[f"{prefix}/Top_Process_VRAM_GB"] = top_proc.usedGpuMemory / (1024**3)
                    
                    # Gather human-readable process info for the console
                    proc_details = []
                    for proc in processes:
                        vram_gb = proc.usedGpuMemory / (1024**3)
                        try:
                            # Use psutil to get the actual command name and user
                            os_proc = psutil.Process(proc.pid)
                            cmd_name = os_proc.name()
                            user = os_proc.username()
                            proc_details.append(f"{cmd_name} (PID {proc.pid}, {user}): {vram_gb:.1f}GB")
                        except (psutil.NoSuchProcess, psutil.AccessDenied):
                            proc_details.append(f"PID {proc.pid}: {vram_gb:.1f}GB")
                    
                    console_output.append(f"GPU {i} [{util.gpu}% Util] -> " + " | ".join(proc_details))
                else:
                    metrics[f"{prefix}/Top_Process_VRAM_GB"] = 0.0
                    console_output.append(f"GPU {i} is IDLE")

            # Log to W&B
            wandb.log(metrics)
            
            # Print to console
            print("\n".join(console_output))
            print("-" * 60)
            
            time.sleep(interval)
            
    except KeyboardInterrupt:
        print("\nMonitoring stopped safely.")
    finally:
        pynvml.nvmlShutdown()
        wandb.finish()

if __name__ == "__main__":
    monitor_gpus_with_processes()
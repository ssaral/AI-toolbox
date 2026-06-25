import time
import socket
from datetime import datetime

import wandb
import pynvml
import psutil

# =========================================================
# Configuration
# =========================================================

WANDB_PROJECT = "h200-cluster-monitoring"
WANDB_ENTITY = "ssaral-india"

LOG_INTERVAL_SECONDS = 300  # 5 mins

HOSTNAME = socket.gethostname()

# =========================================================
# W&B Helpers
# =========================================================

def get_run_name():
    return f"{HOSTNAME}-{datetime.now().strftime('%Y-%m-%d')}"


def init_wandb():
    run = wandb.init(
        project=WANDB_PROJECT,
        entity=WANDB_ENTITY,
        name=get_run_name(),
        reinit=True,
        tags=[HOSTNAME],
        config={
            "hostname": HOSTNAME,
            "monitor_interval_sec": LOG_INTERVAL_SECONDS,
        },
    )

    # Better chart alignment
    wandb.define_metric("timestamp")
    wandb.define_metric("*", step_metric="timestamp")

    return run


# =========================================================
# Main Monitoring Function
# =========================================================

def monitor_gpus_with_processes(interval=300):

    # Initialize NVML
    pynvml.nvmlInit()
    device_count = pynvml.nvmlDeviceGetCount()

    print(f"Monitoring {device_count} GPUs")
    print(f"W&B Project: {WANDB_ENTITY}/{WANDB_PROJECT}")
    print(f"Hostname: {HOSTNAME}")
    print("Press Ctrl+C to stop.")
    print("-" * 80)

    current_day = datetime.now().date()
    run = init_wandb()

    try:
        while True:

            # =================================================
            # Rotate W&B run at midnight
            # =================================================

            new_day = datetime.now().date()

            if new_day != current_day:
                print("\n[INFO] New day detected. Rotating W&B run...\n")

                wandb.finish()

                current_day = new_day
                run = init_wandb()

            # =================================================
            # Metrics Containers
            # =================================================

            metrics = {
                "timestamp": int(time.time())
            }

            console_output = [
                f"\n--- Time: {time.strftime('%Y-%m-%d %H:%M:%S')} ---"
            ]

            gpu_utils = []
            gpu_memory_used = []
            gpu_power = []
            gpu_temps = []

            # =================================================
            # System Metrics
            # =================================================

            metrics["System/CPU_Utilization_pct"] = psutil.cpu_percent()
            metrics["System/RAM_Utilization_pct"] = psutil.virtual_memory().percent

            # =================================================
            # Per-GPU Monitoring
            # =================================================

            for i in range(device_count):

                try:
                    handle = pynvml.nvmlDeviceGetHandleByIndex(i)

                    prefix = f"GPU_{i}"

                    # ---------------------------------------------
                    # GPU Identity
                    # ---------------------------------------------

                    gpu_name = pynvml.nvmlDeviceGetName(handle)
                    gpu_uuid = pynvml.nvmlDeviceGetUUID(handle)

                    # ---------------------------------------------
                    # Hardware Metrics
                    # ---------------------------------------------

                    util = pynvml.nvmlDeviceGetUtilizationRates(handle)

                    mem = pynvml.nvmlDeviceGetMemoryInfo(handle)

                    power = (
                        pynvml.nvmlDeviceGetPowerUsage(handle) / 1000.0
                    )

                    temp = pynvml.nvmlDeviceGetTemperature(
                        handle,
                        pynvml.NVML_TEMPERATURE_GPU
                    )

                    memory_used_gb = mem.used / (1024 ** 3)
                    memory_total_gb = mem.total / (1024 ** 3)

                    memory_pct = (mem.used / mem.total) * 100

                    # ---------------------------------------------
                    # Per-GPU Metrics
                    # ---------------------------------------------

                    metrics.update({

                        # Identity
                        f"{prefix}/Name": gpu_name,
                        f"{prefix}/UUID": gpu_uuid,

                        # Utilization
                        f"{prefix}/Utilization_pct": util.gpu,

                        # Memory
                        f"{prefix}/Memory_Used_GB": memory_used_gb,
                        f"{prefix}/Memory_Total_GB": memory_total_gb,
                        f"{prefix}/Memory_Utilization_pct": memory_pct,

                        # Power + Temp
                        f"{prefix}/Power_Usage_W": power,
                        f"{prefix}/Temp_C": temp,
                    })

                    # ---------------------------------------------
                    # Combined Multi-GPU Charts
                    # ---------------------------------------------

                    metrics[f"All_GPUs/Utilization/GPU_{i}"] = util.gpu

                    metrics[f"All_GPUs/Memory_Used_GB/GPU_{i}"] = memory_used_gb

                    metrics[f"All_GPUs/Power_W/GPU_{i}"] = power

                    metrics[f"All_GPUs/Temp_C/GPU_{i}"] = temp

                    # ---------------------------------------------
                    # Cluster Summary Aggregates
                    # ---------------------------------------------

                    gpu_utils.append(util.gpu)
                    gpu_memory_used.append(memory_used_gb)
                    gpu_power.append(power)
                    gpu_temps.append(temp)

                    # ---------------------------------------------
                    # Process Monitoring
                    # ---------------------------------------------

                    processes = (
                        pynvml.nvmlDeviceGetComputeRunningProcesses(handle)
                    )

                    metrics[f"{prefix}/Active_Processes"] = len(processes)

                    if processes:

                        top_proc = max(
                            processes,
                            key=lambda p: p.usedGpuMemory
                        )

                        metrics[
                            f"{prefix}/Top_Process_VRAM_GB"
                        ] = (
                            top_proc.usedGpuMemory / (1024 ** 3)
                        )

                        proc_details = []

                        sorted_processes = sorted(
                            processes,
                            key=lambda p: p.usedGpuMemory,
                            reverse=True
                        )[:3]

                        for proc in sorted_processes:

                            vram_gb = (
                                proc.usedGpuMemory / (1024 ** 3)
                            )

                            try:
                                os_proc = psutil.Process(proc.pid)

                                cmd_name = os_proc.name()
                                user = os_proc.username()

                                try:
                                    full_cmd = " ".join(os_proc.cmdline())

                                    # Avoid gigantic console spam
                                    if len(full_cmd) > 120:
                                        full_cmd = full_cmd[:117] + "..."

                                except Exception:
                                    full_cmd = cmd_name

                                proc_details.append(
                                    f"{user} | PID {proc.pid} | "
                                    f"{vram_gb:.1f}GB | "
                                    f"{full_cmd}"
                                )
                                # cmd_name = os_proc.name()
                                # user = os_proc.username()

                                # proc_details.append(
                                #     f"{cmd_name} "
                                #     f"(PID {proc.pid}, {user}): "
                                #     f"{vram_gb:.1f}GB"
                                # )

                            except (
                                psutil.NoSuchProcess,
                                psutil.AccessDenied
                            ):
                                proc_details.append(
                                    f"PID {proc.pid}: "
                                    f"{vram_gb:.1f}GB"
                                )

                        console_output.append(
                            f"GPU {i} "
                            f"[{gpu_name}] "
                            f"[{util.gpu}% Util | "
                            f"{memory_used_gb:.1f}/"
                            f"{memory_total_gb:.1f} GB] "
                            f"-> "
                            + " | ".join(proc_details)
                        )

                    else:

                        metrics[
                            f"{prefix}/Top_Process_VRAM_GB"
                        ] = 0.0

                        console_output.append(
                            f"GPU {i} "
                            f"[{gpu_name}] "
                            f"is IDLE"
                        )

                except pynvml.NVMLError as e:

                    console_output.append(
                        f"GPU {i} ERROR: {str(e)}"
                    )

                    continue

            # =================================================
            # Cluster-Level Aggregate Metrics
            # =================================================

            if gpu_utils:

                metrics["Cluster/Avg_GPU_Utilization_pct"] = (
                    sum(gpu_utils) / len(gpu_utils)
                )

                metrics["Cluster/Total_GPU_Memory_Used_GB"] = (
                    sum(gpu_memory_used)
                )

                metrics["Cluster/Total_GPU_Power_W"] = (
                    sum(gpu_power)
                )

                metrics["Cluster/Avg_GPU_Temp_C"] = (
                    sum(gpu_temps) / len(gpu_temps)
                )

            # =================================================
            # Log to W&B
            # =================================================

            wandb.log(metrics)

            # =================================================
            # Console Output
            # =================================================

            print("\n".join(console_output))
            print("-" * 80)

            # =================================================
            # Sleep
            # =================================================

            time.sleep(interval)

    except KeyboardInterrupt:

        print("\nMonitoring stopped safely.")

    finally:

        pynvml.nvmlShutdown()
        wandb.finish()


# =========================================================
# Entry Point
# =========================================================

if __name__ == "__main__":

    monitor_gpus_with_processes(
        interval=LOG_INTERVAL_SECONDS
    )

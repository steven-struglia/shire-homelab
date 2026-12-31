// Minimal CUDA sanity check: c[i] = a[i] + b[i] on the GPU, verified on the CPU.
//
// Build:  nvcc -O2 -arch=sm_89 -o build/vector_add cuda/vector_add.cu
// Run:    ./build/vector_add
//
// The flow below is the same one every CUDA program (including llama.cpp) follows:
//   1. host (CPU) memory  -> allocate + fill inputs
//   2. device (GPU) memory -> cudaMalloc
//   3. H2D copy            -> cudaMemcpy over PCIe (through the WSL/Windows driver)
//   4. kernel launch       -> asynchronous; the CPU returns immediately
//   5. synchronize         -> wait for the GPU, surface any launch/execution error
//   6. D2H copy            -> bring the result back
//   7. verify + free

#include <cstdio>
#include <cstdlib>
#include <cmath>
#include <vector>
#include <cuda_runtime.h>

// Every CUDA runtime call returns an error code. Ignoring them is the #1 way
// to get silent garbage, so check each one.
#define CHECK(call)                                                          \
    do {                                                                     \
        cudaError_t err_ = (call);                                           \
        if (err_ != cudaSuccess) {                                           \
            std::fprintf(stderr, "%s:%d %s -> %s\n", __FILE__, __LINE__,     \
                         #call, cudaGetErrorString(err_));                   \
            std::exit(1);                                                    \
        }                                                                    \
    } while (0)

// __global__ = runs on the device, launched from the host.
// Each thread computes one element. blockIdx/blockDim/threadIdx give the
// thread's position in the launch grid.
__global__ void vector_add(const float* a, const float* b, float* c, int n) {
    int i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i < n) {  // the grid is rounded up, so guard the tail
        c[i] = a[i] + b[i];
    }
}

int main() {
    // --- Device identity -------------------------------------------------
    int device = 0;
    cudaDeviceProp prop{};
    CHECK(cudaGetDeviceProperties(&prop, device));
    int driver_ver = 0, runtime_ver = 0;
    CHECK(cudaDriverGetVersion(&driver_ver));    // what the (Windows) driver supports
    CHECK(cudaRuntimeGetVersion(&runtime_ver));  // what we compiled/linked against
    std::printf("GPU: %s | compute capability %d.%d | %.1f GiB | %d SMs\n",
                prop.name, prop.major, prop.minor,
                prop.totalGlobalMem / double(1 << 30), prop.multiProcessorCount);
    std::printf("CUDA driver API %d.%d | runtime %d.%d\n",
                driver_ver / 1000, (driver_ver % 1000) / 10,
                runtime_ver / 1000, (runtime_ver % 1000) / 10);

    // --- 1. Host buffers -------------------------------------------------
    const int n = 1 << 24;  // 16M floats = 64 MiB per buffer
    const size_t bytes = size_t(n) * sizeof(float);
    std::vector<float> h_a(n), h_b(n), h_c(n);
    for (int i = 0; i < n; ++i) {
        h_a[i] = std::sin(float(i));
        h_b[i] = std::cos(float(i));
    }

    // --- 2. Device buffers -----------------------------------------------
    size_t free_before = 0, total = 0;
    CHECK(cudaMemGetInfo(&free_before, &total));
    float *d_a = nullptr, *d_b = nullptr, *d_c = nullptr;
    CHECK(cudaMalloc(&d_a, bytes));
    CHECK(cudaMalloc(&d_b, bytes));
    CHECK(cudaMalloc(&d_c, bytes));
    size_t free_after = 0;
    CHECK(cudaMemGetInfo(&free_after, &total));
    std::printf("VRAM free: %.0f MiB -> %.0f MiB after allocating 3 x %.0f MiB\n",
                free_before / 1048576.0, free_after / 1048576.0, bytes / 1048576.0);

    // --- 3. Host -> device -----------------------------------------------
    CHECK(cudaMemcpy(d_a, h_a.data(), bytes, cudaMemcpyHostToDevice));
    CHECK(cudaMemcpy(d_b, h_b.data(), bytes, cudaMemcpyHostToDevice));

    // --- 4. Launch (timed with CUDA events, which run on the GPU timeline)
    const int threads = 256;
    const int blocks = (n + threads - 1) / threads;
    cudaEvent_t start, stop;
    CHECK(cudaEventCreate(&start));
    CHECK(cudaEventCreate(&stop));
    CHECK(cudaEventRecord(start));
    vector_add<<<blocks, threads>>>(d_a, d_b, d_c, n);
    CHECK(cudaGetLastError());       // catches bad launch configuration
    CHECK(cudaEventRecord(stop));

    // --- 5. Synchronize: catches errors raised while the kernel ran ------
    CHECK(cudaDeviceSynchronize());
    float ms = 0.f;
    CHECK(cudaEventElapsedTime(&ms, start, stop));
    // 2 reads + 1 write per element. Includes first-launch overhead, so this
    // underestimates steady-state bandwidth.
    double gbps = 3.0 * bytes / (ms / 1e3) / 1e9;
    std::printf("Kernel: %d blocks x %d threads, %.3f ms, ~%.0f GB/s effective\n",
                blocks, threads, ms, gbps);

    // --- 6. Device -> host -----------------------------------------------
    CHECK(cudaMemcpy(h_c.data(), d_c, bytes, cudaMemcpyDeviceToHost));

    // --- 7. Verify against the CPU ---------------------------------------
    int mismatches = 0;
    for (int i = 0; i < n; ++i) {
        if (std::fabs(h_c[i] - (h_a[i] + h_b[i])) > 1e-6f) ++mismatches;
    }
    std::printf("Verification: %s (%d mismatches of %d)\n",
                mismatches == 0 ? "PASS" : "FAIL", mismatches, n);

    CHECK(cudaFree(d_a));
    CHECK(cudaFree(d_b));
    CHECK(cudaFree(d_c));
    CHECK(cudaEventDestroy(start));
    CHECK(cudaEventDestroy(stop));
    return mismatches == 0 ? 0 : 1;
}

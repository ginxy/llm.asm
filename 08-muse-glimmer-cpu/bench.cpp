#include "ggml-cpu.h"
#include <omp.h>
#include <cstdint>
#include <chrono>
#include <windows.h>
#include <immintrin.h>

extern "C" void muse_gemv(const uint8_t *, const void *, float *, int, int);

// Both paths use the same persistent team and contiguous rows per worker.
// One barrier per projection mimics sequential GEMV dispatch.
extern "C" __declspec(dllexport)
double sweep(ggml_vec_dot_t reference, const uint8_t ** weights, int count,
             const void * input, float * output, int cols, int rows, int threads,
             const DWORD_PTR * masks) {
    const int blocks = cols / 256;
    const std::size_t stride = static_cast<std::size_t>(blocks) * 144;
    using Clock = std::chrono::steady_clock;
    Clock::time_point start, finish;
    int failed = 0;
    omp_set_dynamic(0);
    #pragma omp parallel num_threads(threads) reduction(|:failed)
    {
        int id = omp_get_thread_num();
        int n = omp_get_num_threads();
        DWORD_PTR old = (masks && id < threads) ? SetThreadAffinityMask(GetCurrentThread(), masks[id]) : 0;
        failed |= n != threads || (masks && !old);
        int lo = rows * id / n, hi = rows * (id + 1) / n;
        #pragma omp barrier
        #pragma omp single
        start = Clock::now();
        for (int i = 0; i < count; ++i) {
            const uint8_t * w = weights[i] + static_cast<std::size_t>(lo) * stride;
            float * dst = output + static_cast<std::size_t>(i) * rows + lo;
            if (!input) {
                // Read-only control, same pages, partitions and barriers.
                __m256i acc = _mm256_setzero_si256();
                const std::size_t span = static_cast<std::size_t>(hi - lo) * stride;
                for (std::size_t j = 0; j < span; j += 32)
                    acc = _mm256_xor_si256(acc, _mm256_loadu_si256((const __m256i *)(w+j)));
                asm volatile("" :: "x"(acc) : "memory");
            } else if (reference) {
                for (int j = 0; j < hi-lo; ++j)
                    reference(cols, dst+j, 0, w+static_cast<std::size_t>(j)*stride, 0, input, 0, 1);
            } else {
                muse_gemv(w, input, dst, blocks, hi-lo);
            }
            #pragma omp barrier
        }
        #pragma omp single
        finish = Clock::now();
        if (old && !SetThreadAffinityMask(GetCurrentThread(), old)) failed = 1;
    }
    return failed ? -1 : std::chrono::duration<double>(finish-start).count();
}

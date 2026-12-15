# TCP isolation during real inference

Windows reported only loopback listeners and connections in 22 samples over 75.351 seconds. The sampling covered the disposable YGGDRASIL backend, its separate CPU-only Ollama service and that service's observed child and grandchild processes. The application had one local listener and exchanged TCP traffic with its separate Ollama endpoint in 18 samples. WATCHTOWER stayed disabled. The installed Genesis world remained ready on its original process throughout the sample window. [Structured observations](companion-loopback-observation.json).

This was a passive sample of TCP metadata. It supplements the capability and controlled transport tests. It records the sampled window and process set only.

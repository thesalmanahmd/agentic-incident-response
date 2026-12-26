# OOMKilled: container exceeded its memory limit

Signals: restarts keep rising, last exit reason is OOMKilled, peak memory sits close to the limit.

Action: raise_memory

Raise the memory limit by half, then watch usage. If the peak keeps growing with steady traffic, look for a memory leak before raising it again.

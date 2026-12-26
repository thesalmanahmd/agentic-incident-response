# ImagePullBackOff: the node cannot pull the image

Signals: no pods become ready, restarts stay at zero, last exit reason is ImagePullBackOff.

Action: none

Check the image tag, the registry credentials and the pull secret. Restarting does not help, because the same image is requested again.

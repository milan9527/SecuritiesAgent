# Android 构建环境 (ARM64 主机可用)。Google 只提供 x86-64 版 aapt2, 因此仅对它使用 qemu 用户态模拟。
FROM debian:bookworm-slim
RUN dpkg --add-architecture amd64 && apt-get update && apt-get install -y --no-install-recommends \
    openjdk-17-jdk-headless curl unzip ca-certificates qemu-user libc6:amd64 libgcc-s1:amd64 \
    && rm -rf /var/lib/apt/lists/*
ENV ANDROID_HOME=/opt/android-sdk
RUN curl -fsSLo /tmp/t.zip https://dl.google.com/android/repository/commandlinetools-linux-11076708_latest.zip \
    && mkdir -p $ANDROID_HOME/cmdline-tools && unzip -q /tmp/t.zip -d $ANDROID_HOME/cmdline-tools \
    && mv $ANDROID_HOME/cmdline-tools/cmdline-tools $ANDROID_HOME/cmdline-tools/latest && rm /tmp/t.zip \
    && (yes | $ANDROID_HOME/cmdline-tools/latest/bin/sdkmanager --licenses >/dev/null) \
    && $ANDROID_HOME/cmdline-tools/latest/bin/sdkmanager "platforms;android-35" "build-tools;35.0.0" >/dev/null
RUN printf '#!/bin/sh\nexec qemu-x86_64 /opt/android-sdk/build-tools/35.0.0/aapt2 "$@"\n' > /usr/local/bin/aapt2 \
    && chmod +x /usr/local/bin/aapt2 && aapt2 version
RUN curl -fsSLo /tmp/g.zip https://services.gradle.org/distributions/gradle-8.11.1-bin.zip \
    && echo "f397b287023acdba1e9f6fc5ea72d22dd63669d59ed4a289a29b1a76eee151c6  /tmp/g.zip" | sha256sum -c - \
    && unzip -q /tmp/g.zip -d /opt && rm /tmp/g.zip
ENV PATH=/opt/gradle-8.11.1/bin:/opt/android-sdk/build-tools/35.0.0:$PATH GRADLE_USER_HOME=/tmp/gradle
RUN mkdir -p /tmp/gradle && chmod 777 /tmp/gradle
WORKDIR /work

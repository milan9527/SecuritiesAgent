#!/usr/bin/env python3
"""
部署脚本 - securities-trading-cc (us-east-1)。直接调用 AWS API, 不使用 CloudFormation / CDK。

只向已有资源 (现有 VPC / ECS / S3 / CloudFront / AgentCore) 发布新版本, 不创建或删除基础设施。

用法 (使用 backend/.venv 的 python):
  python infra/deploy_aws.py status      # 查看线上状态
  python infra/deploy_aws.py frontend    # 构建前端 → S3 → CloudFront 失效
  python infra/deploy_aws.py backend     # 构建镜像 → ECR → AgentCore Runtime → ECS
  python infra/deploy_aws.py android     # 构建签名 APK → S3 (签名密钥由环境变量传入, 见 android/README.md)
  python infra/deploy_aws.py all         # backend + frontend
"""
from __future__ import annotations

import base64
import json
import os
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

import boto3

REGION = "us-east-1"
PROJECT = "securities-trading-cc"
SERVICE = "backend"
REPO = f"{PROJECT}-backend"
WEB_BUCKET = f"{PROJECT}-web-632930644527-us-east-1"
DISTRIBUTION_ID = "E3HH2Q94JAJUMM"
RUNTIME_ID = "SecuritiesTradingCcAgent-hupUVh2j1u"
ANDROID_IMAGE = "stockagent-android-build"

ROOT = Path(__file__).resolve().parent.parent


def client(name: str):
    return boto3.client(name, region_name=REGION)


def run(*cmd: str, cwd: Path | None = None, stdin: str | None = None) -> None:
    print("  $", " ".join(cmd))
    subprocess.run(cmd, cwd=cwd, input=stdin, text=True, check=True)


def push_image() -> str:
    """构建并推送镜像, 返回带时间戳标签的 URI (便于回滚); 同时更新 :latest。"""
    auth = client("ecr").get_authorization_token()["authorizationData"][0]
    registry = auth["proxyEndpoint"].removeprefix("https://")
    password = base64.b64decode(auth["authorizationToken"]).decode().split(":", 1)[1]
    run("docker", "login", "--username", "AWS", "--password-stdin", registry, stdin=password)
    tag = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    uri = f"{registry}/{REPO}:{tag}"
    latest = f"{registry}/{REPO}:latest"
    run("docker", "build", "--platform", "linux/arm64", "-t", uri, "-t", latest, ".", cwd=ROOT / "backend")
    run("docker", "push", uri)
    run("docker", "push", latest)
    return uri


def update_runtime(uri: str) -> None:
    ac = client("bedrock-agentcore-control")
    cur = ac.get_agent_runtime(agentRuntimeId=RUNTIME_ID)
    net = cur["networkConfiguration"]
    net.get("networkModeConfig", {}).pop("requireServiceS3Endpoint", None)  # 不可变字段, 回传会报错
    keep = ("roleArn", "environmentVariables", "filesystemConfigurations", "lifecycleConfiguration",
            "metadataConfiguration", "protocolConfiguration", "authorizerConfiguration",
            "requestHeaderConfiguration", "description")
    ac.update_agent_runtime(
        agentRuntimeId=RUNTIME_ID, networkConfiguration=net,
        agentRuntimeArtifact={"containerConfiguration": {"containerUri": uri}},
        **{k: cur[k] for k in keep if cur.get(k)},
    )
    while (cur := ac.get_agent_runtime(agentRuntimeId=RUNTIME_ID))["status"] == "UPDATING":
        time.sleep(3)
    print(f"  Runtime v{cur['agentRuntimeVersion']}: {cur['status']}")
    if cur["status"] != "READY":
        raise SystemExit("AgentCore Runtime 更新失败, 已停止 (ECS 未更新)")


def update_service(uri: str) -> None:
    """基于线上当前任务定义注册新版本 (只换镜像), 滚动更新并等待稳定。"""
    ecs = client("ecs")
    svc = ecs.describe_services(cluster=PROJECT, services=[SERVICE])["services"][0]
    td = ecs.describe_task_definition(taskDefinition=svc["taskDefinition"])["taskDefinition"]
    keep = ("family", "taskRoleArn", "executionRoleArn", "networkMode", "containerDefinitions", "volumes",
            "placementConstraints", "requiresCompatibilities", "cpu", "memory", "runtimePlatform",
            "ephemeralStorage")
    spec = {k: td[k] for k in keep if td.get(k)}
    spec["containerDefinitions"][0]["image"] = uri
    arn = ecs.register_task_definition(**spec)["taskDefinition"]["taskDefinitionArn"]
    ecs.update_service(cluster=PROJECT, service=SERVICE, taskDefinition=arn)
    print(f"  ECS → {arn.rsplit('/', 1)[1]}, 等待滚动更新 (回滚: 把服务改回 {svc['taskDefinition'].rsplit('/', 1)[1]})")
    ecs.get_waiter("services_stable").wait(cluster=PROJECT, services=[SERVICE])
    print("  ECS 已稳定")


def deploy_backend() -> None:
    uri = push_image()
    update_runtime(uri)  # 先更新 Runtime: ECS 可能下发旧 SDK 不支持的模型
    update_service(uri)


def deploy_frontend() -> None:
    run("npm", "run", "build", cwd=ROOT / "frontend")
    run("aws", "s3", "sync", "dist/", f"s3://{WEB_BUCKET}/", "--delete",
        "--exclude", "android/*", "--region", REGION, cwd=ROOT / "frontend")  # android/ 存放安装包, 不随前端清理
    invalidate("/*")


def invalidate(path: str) -> None:
    client("cloudfront").create_invalidation(
        DistributionId=DISTRIBUTION_ID,
        InvalidationBatch={"Paths": {"Quantity": 1, "Items": [path]}, "CallerReference": str(time.time())},
    )
    print("  CloudFront 缓存失效已提交")


def build_apk(*tasks: str) -> None:
    """在容器内构建正式签名包。密钥文件只写入临时目录, 用完即删。"""
    keystore = os.environ.get("ANDROID_KEYSTORE_BASE64")
    if not keystore or not os.environ.get("ANDROID_KEY_PASSWORD"):
        raise SystemExit("缺少签名密钥环境变量, 用法见 android/README.md")
    run("docker", "build", "-q", "-t", ANDROID_IMAGE, "-", stdin=(ROOT / "android/Dockerfile").read_text())
    cache = Path.home() / ".cache/stockagent-gradle"
    cache.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / "release.p12").write_bytes(base64.b64decode(keystore))
        run("docker", "run", "--rm", "-u", f"{os.getuid()}:{os.getgid()}", "-e", "HOME=/tmp",
            "-e", "ANDROID_USER_HOME=/tmp/.android", "-e", "ANDROID_KEYSTORE=/keys/release.p12",
            "-e", "ANDROID_KEY_PASSWORD", "-v", f"{tmp}:/keys:ro", "-v", f"{cache}:/tmp/gradle",
            "-v", f"{ROOT / 'android'}:/work", ANDROID_IMAGE, "gradle", "--no-daemon", "-q",
            "-Pandroid.aapt2FromMavenOverride=/usr/local/bin/aapt2", *tasks)


def deploy_android() -> None:
    build_apk(":app:assembleRelease")
    version = json.loads((ROOT / "android/release.json").read_text())["versionName"]
    apk = (ROOT / "android/app/build/outputs/apk/release/app-release.apk").read_bytes()
    # 固定地址供下载页使用; 带版本号的副本用于回滚
    for key in (f"android/stockagent-{version}.apk", "android/stockagent.apk"):
        client("s3").put_object(
            Bucket=WEB_BUCKET, Key=key, Body=apk, ContentType="application/vnd.android.package-archive",
            ContentDisposition=f'attachment; filename="stockagent-{version}.apk"', CacheControl="no-cache")
    invalidate("/android/*")
    print(f"  已发布 Android {version} ({len(apk) // 1024} KB)")


def status() -> None:
    svc = client("ecs").describe_services(cluster=PROJECT, services=[SERVICE])["services"][0]
    print(f"ECS       {svc['runningCount']}/{svc['desiredCount']} {svc['taskDefinition'].rsplit('/', 1)[1]}")
    rt = client("bedrock-agentcore-control").get_agent_runtime(agentRuntimeId=RUNTIME_ID)
    print(f"Runtime   v{rt['agentRuntimeVersion']} {rt['status']}")
    db = client("rds").describe_db_clusters(DBClusterIdentifier=f"{PROJECT}-aurora")["DBClusters"][0]
    print(f"Aurora    {db['Status']}")
    cache = client("elasticache").describe_serverless_caches(ServerlessCacheName=f"{PROJECT}-redis")
    print(f"Redis     {cache['ServerlessCaches'][0]['Status']}")
    dist = client("cloudfront").get_distribution(Id=DISTRIBUTION_ID)["Distribution"]
    print(f"CloudFront {dist['Status']} https://{dist['DomainName']}")


COMMANDS = {
    "status": (status,),
    "frontend": (deploy_frontend,),
    "backend": (deploy_backend,),
    "android": (deploy_android,),
    "all": (deploy_backend, deploy_frontend),
}

if __name__ == "__main__":
    steps = COMMANDS.get(sys.argv[1] if len(sys.argv) == 2 else "")
    if not steps:
        raise SystemExit(__doc__)
    for step in steps:
        step()

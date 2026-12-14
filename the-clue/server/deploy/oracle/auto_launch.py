"""Oracle 무료 Ampere(A1) 서버를 자리가 날 때까지 자동으로 만들기 시도합니다.

    python auto_launch.py                 # ~/.oci/config(DEFAULT) 사용
    python auto_launch.py --interval 180  # 시도 간격(초)

하는 일
1. 네트워크 준비(없으면 만듦): VCN 'theclue-vcn'(10.0.0.0/16), 인터넷 게이트웨이, 기본 경로 0.0.0.0/0,
   보안 목록 수신 TCP 22·80·443, 공용 서브넷 'theclue-public'(10.0.0.0/24)
2. Ubuntu 24.04(aarch64) 최신 이미지 찾기
3. 'the-clue-api' 인스턴스 생성 시도: OCPU/메모리 4/24 → 2/12 → 1/6 순서, 모두 자리가 없으면 간격만큼 쉬고 다시
4. 성공하면 Running 까지 기다리고 공인 IP 를 출력, deploy/oracle/instance.json 에 기록
이미 'the-clue-api' 가 있으면 새로 만들지 않고 그 IP 만 알려 줍니다. 비밀 값은 출력하지 않습니다.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

import oci

NAME = "the-clue-api"
SHAPE = "VM.Standard.A1.Flex"
SIZES = [(4, 24), (2, 12), (1, 6)]
HERE = Path(__file__).resolve().parent
SSH_PUB = Path(os.path.expanduser("~/.ssh/theclue_oracle.pub"))


def log(msg: str) -> None:
    print(time.strftime("%H:%M:%S"), msg, flush=True)


def ensure_network(net: oci.core.VirtualNetworkClient, comp: str) -> str:
    vcns = [v for v in net.list_vcns(comp).data if v.display_name == "theclue-vcn" and v.lifecycle_state == "AVAILABLE"]
    if vcns:
        vcn = vcns[0]
    else:
        log("네트워크(VCN) 만들기")
        vcn = net.create_vcn(oci.core.models.CreateVcnDetails(compartment_id=comp, cidr_blocks=["10.0.0.0/16"], display_name="theclue-vcn", dns_label="theclue")).data
        vcn = oci.wait_until(net, net.get_vcn(vcn.id), "lifecycle_state", "AVAILABLE").data

    igws = [g for g in net.list_internet_gateways(comp, vcn_id=vcn.id).data if g.lifecycle_state == "AVAILABLE"]
    if igws:
        igw = igws[0]
    else:
        log("인터넷 게이트웨이 만들기")
        igw = net.create_internet_gateway(oci.core.models.CreateInternetGatewayDetails(compartment_id=comp, vcn_id=vcn.id, is_enabled=True, display_name="theclue-igw")).data
        igw = oci.wait_until(net, net.get_internet_gateway(igw.id), "lifecycle_state", "AVAILABLE").data

    rt = net.get_route_table(vcn.default_route_table_id).data
    if not any(r.destination == "0.0.0.0/0" for r in rt.route_rules):
        log("기본 경로(0.0.0.0/0 → 인터넷) 추가")
        rules = list(rt.route_rules) + [oci.core.models.RouteRule(destination="0.0.0.0/0", destination_type="CIDR_BLOCK", network_entity_id=igw.id)]
        net.update_route_table(rt.id, oci.core.models.UpdateRouteTableDetails(route_rules=rules))

    sl = net.get_security_list(vcn.default_security_list_id).data
    have = {(r.tcp_options.destination_port_range.min if r.tcp_options and r.tcp_options.destination_port_range else None) for r in sl.ingress_security_rules if r.protocol == "6"}
    add = [p for p in (22, 80, 443) if p not in have]
    if add:
        log(f"보안 목록에 수신 포트 열기: {add}")
        rules = list(sl.ingress_security_rules) + [
            oci.core.models.IngressSecurityRule(
                protocol="6", source="0.0.0.0/0", source_type="CIDR_BLOCK",
                tcp_options=oci.core.models.TcpOptions(destination_port_range=oci.core.models.PortRange(min=p, max=p)),
            )
            for p in add
        ]
        net.update_security_list(sl.id, oci.core.models.UpdateSecurityListDetails(ingress_security_rules=rules))

    subs = [s for s in net.list_subnets(comp, vcn_id=vcn.id).data if s.display_name == "theclue-public" and s.lifecycle_state == "AVAILABLE"]
    if subs:
        return subs[0].id
    log("공용 서브넷 만들기")
    sub = net.create_subnet(
        oci.core.models.CreateSubnetDetails(
            compartment_id=comp, vcn_id=vcn.id, cidr_block="10.0.0.0/24", display_name="theclue-public", dns_label="pub",
            prohibit_public_ip_on_vnic=False, route_table_id=vcn.default_route_table_id, security_list_ids=[vcn.default_security_list_id],
        )
    ).data
    return oci.wait_until(net, net.get_subnet(sub.id), "lifecycle_state", "AVAILABLE").data.id


def find_image(compute: oci.core.ComputeClient, comp: str) -> str:
    imgs = compute.list_images(comp, operating_system="Canonical Ubuntu", operating_system_version="24.04", shape=SHAPE, sort_by="TIMECREATED", sort_order="DESC").data
    imgs = [i for i in imgs if "Minimal" not in (i.display_name or "")] or imgs
    if not imgs:
        raise SystemExit("Ubuntu 24.04 aarch64 이미지를 찾지 못했어요")
    log(f"이미지: {imgs[0].display_name}")
    return imgs[0].id


def public_ip(compute, net, comp: str, inst_id: str) -> str | None:
    for att in compute.list_vnic_attachments(comp, instance_id=inst_id).data:
        if att.lifecycle_state == "ATTACHED":
            ip = net.get_vnic(att.vnic_id).data.public_ip
            if ip:
                return ip
    return None


def existing(compute, comp: str):
    for i in compute.list_instances(comp, display_name=NAME).data:
        if i.lifecycle_state not in ("TERMINATED", "TERMINATING"):
            return i
    return None


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--interval", type=int, default=180)
    ap.add_argument("--max-hours", type=float, default=48)
    a = ap.parse_args()

    cfg = oci.config.from_file()
    oci.config.validate_config(cfg)
    comp = cfg["tenancy"]
    identity = oci.identity.IdentityClient(cfg)
    compute = oci.core.ComputeClient(cfg)
    net = oci.core.VirtualNetworkClient(cfg)
    ad = identity.list_availability_domains(comp).data[0].name
    log(f"리전 {cfg['region']}, 가용 영역 {ad}")

    for i in range(20):  # 새 API 키가 compute·network 에 반영될 때까지(보통 몇 분)
        try:
            inst = existing(compute, comp)
            net.list_vcns(comp, limit=1)
            break
        except oci.exceptions.ServiceError as e:
            if e.status != 401 or i == 19:
                raise
            log("API 키 반영 대기 중(401)… 60초 뒤 다시")
            time.sleep(60)
    if inst is None:
        for i in range(20):  # 네트워크 쓰기(보안 목록 등)도 키 반영 전엔 401 이 날 수 있음. 여러 번 해도 안전(있으면 건너뜀)
            try:
                subnet_id = ensure_network(net, comp)
                image_id = find_image(compute, comp)
                break
            except oci.exceptions.ServiceError as e:
                if e.status != 401 or i == 19:
                    raise
                log("네트워크 설정 중 401(키 반영 대기)… 60초 뒤 다시")
                time.sleep(60)
        ssh_key = SSH_PUB.read_text().strip()
        deadline = time.time() + a.max_hours * 3600
        attempt = 0
        auth_fail = 0
        def try_launch(ocpus: int, mem: int):
            """한 크기로 생성 시도. 성공하면 인스턴스, 자리 없음·한도면 None, 429 면 'retry'."""
            nonlocal auth_fail
            try:
                inst = compute.launch_instance(
                    oci.core.models.LaunchInstanceDetails(
                        availability_domain=ad, compartment_id=comp, display_name=NAME, shape=SHAPE,
                        shape_config=oci.core.models.LaunchInstanceShapeConfigDetails(ocpus=ocpus, memory_in_gbs=mem),
                        source_details=oci.core.models.InstanceSourceViaImageDetails(image_id=image_id, boot_volume_size_in_gbs=50),
                        create_vnic_details=oci.core.models.CreateVnicDetails(subnet_id=subnet_id, assign_public_ip=True),
                        metadata={"ssh_authorized_keys": ssh_key},
                    )
                ).data
                log(f"생성 성공: {ocpus} OCPU / {mem}GB (시도 {attempt}회차)")
                return inst
            except oci.exceptions.ServiceError as e:
                if e.status == 429:
                    log(f"{ocpus}/{mem}GB: 요청이 많아 잠시 대기(429)")
                    return "retry"
                if "capacity" in (e.message or "").lower():
                    log(f"{ocpus}/{mem}GB 자리 없음")
                    return None
                if e.status == 400 and "LimitExceeded" in (e.code or ""):
                    log(f"{ocpus}/{mem}GB 한도 초과(무료 범위)")
                    return None
                log(f"오류 {e.status} {e.code}: {(e.message or '')[:200]}")
                if e.status in (401, 404):
                    auth_fail += 1  # 새 API 키는 서비스마다 반영에 몇 분 걸림
                    if auth_fail > 15:
                        raise SystemExit("권한·설정 오류가 계속돼 멈춤(API 키 등록·config 를 확인하세요)")
                return None

        while inst is None and time.time() < deadline:
            attempt += 1
            for n, (ocpus, mem) in enumerate(SIZES):
                for retry in range(4):
                    if n or retry:
                        time.sleep(45 if retry else 30)  # 연달아 보내면 429 가 나서 간격을 둠
                    r = try_launch(ocpus, mem)
                    if r != "retry":
                        break
                if r not in (None, "retry"):
                    inst = r
                    break
            if inst is None:
                time.sleep(a.interval)
        if inst is None:
            raise SystemExit(f"{a.max_hours}시간 동안 자리가 나지 않았어요")
    else:
        log(f"이미 있는 인스턴스 사용: {inst.lifecycle_state}")

    inst = oci.wait_until(compute, compute.get_instance(inst.id), "lifecycle_state", "RUNNING", max_wait_seconds=900).data
    ip = None
    for _ in range(30):
        ip = public_ip(compute, net, comp, inst.id)
        if ip:
            break
        time.sleep(10)
    info = {"id": inst.id, "name": NAME, "shape": inst.shape, "ocpus": inst.shape_config.ocpus, "memory_gb": inst.shape_config.memory_in_gbs, "public_ip": ip}
    (HERE / "instance.json").write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
    log(f"RUNNING. 공인 IP: {ip}")
    print("PUBLIC_IP=" + (ip or ""))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(130)

#!/usr/bin/env python3
"""把小米云台摄像头封装成最小 ONVIF 设备，供 EasyNVR 调用 PTZ。"""

from __future__ import annotations

import base64
import hashlib
import http.cookiejar
import json
import logging
import os
import random
import re
import socket
import struct
import threading
import time
import urllib.parse
import urllib.request
import uuid
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from cryptography.hazmat.backends import default_backend
from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes


SOAP12_NS = "http://www.w3.org/2003/05/soap-envelope"
SOAP11_NS = "http://schemas.xmlsoap.org/soap/envelope/"
DEVICE_NS = "http://www.onvif.org/ver10/device/wsdl"
MEDIA_NS = "http://www.onvif.org/ver10/media/wsdl"
PTZ_NS = "http://www.onvif.org/ver20/ptz/wsdl"
SCHEMA_NS = "http://www.onvif.org/ver10/schema"
WSA_NS = "http://www.w3.org/2005/08/addressing"

for prefix, namespace in {
    "s": SOAP12_NS,
    "tds": DEVICE_NS,
    "trt": MEDIA_NS,
    "tptz": PTZ_NS,
    "tt": SCHEMA_NS,
    "wsa": WSA_NS,
}.items():
    ET.register_namespace(prefix, namespace)


def env(name: str, default: str) -> str:
    return os.environ.get(name, default).strip()


CONFIG = {
    "listen_host": env("ONVIF_LISTEN_HOST", "0.0.0.0"),
    "http_port": int(env("ONVIF_HTTP_PORT", "18080")),
    "public_host": env("ONVIF_PUBLIC_HOST", "127.0.0.1"),
    "rtsp_url": env("RTSP_URL", "rtsp://127.0.0.1:8554/mi_cam_rec"),
    "snapshot_url": env(
        "SNAPSHOT_URL",
        "http://127.0.0.1:1984/api/frame.jpeg?src=mi_cam",
    ),
    "profile_token": env("ONVIF_PROFILE_TOKEN", "profile_1"),
    "device_name": env("ONVIF_DEVICE_NAME", "小米云台2K版"),
    "model": env("XIAOMI_MODEL", "xiaomi.camera.model"),
    "firmware": env("ONVIF_FIRMWARE", "xiaomi-onvif-ptz-bridge"),
    "serial": env("ONVIF_SERIAL", "xiaomi-camera"),
    "xiaomi_config": env("XIAOMI_CONFIG_PATH", "/config/go2rtc.yaml"),
    "xiaomi_user_id": env("XIAOMI_USER_ID", ""),
    "xiaomi_did": env("XIAOMI_DID", ""),
    "xiaomi_local_ip": env("XIAOMI_LOCAL_IP", ""),
    "xiaomi_pass_token": env("XIAOMI_PASS_TOKEN", ""),
    "xiaomi_sid": env("XIAOMI_SID", "xiaomiio"),
    "xiaomi_base_url": env("XIAOMI_BASE_URL", "https://api.io.mi.com/app"),
    "xiaomi_user_agent": env("XIAOMI_USER_AGENT", "MiHome/8.0"),
    "miio_timeout": float(env("MIIO_TIMEOUT", "5")),
    "ptz_async": env("PTZ_ASYNC", "true").lower() != "false",
}

XADDR_BASE = f"http://{CONFIG['public_host']}:{CONFIG['http_port']}/onvif"
PTZ_OPERATIONS = {
    "right": 1,
    "left": 2,
    "down": 3,
    "up": 4,
}
PTZ_CALIBRATE_OPERATION = 5


class XiaomiCloudClient:
    """使用 go2rtc 保存的 passToken 读取小米云设备信息。"""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._ssecurity: bytes | None = None
        self._cookie_header: str | None = None
        self._login_at = 0.0

    def local_miio_token(self) -> str:
        devices = self._cloud_request(
            "/home/device_list",
            '{"getVirtualModel":true,"getHuamiDevices":1}',
        )
        for device in devices.get("list", []) if isinstance(devices, dict) else []:
            if str(device.get("did")) == CONFIG["xiaomi_did"]:
                token = str(device.get("token") or "")
                if re.fullmatch(r"[0-9a-fA-F]{32}", token):
                    return token.lower()
                raise RuntimeError("小米设备列表返回的本地 token 格式不正确")
        raise RuntimeError("小米设备列表中没有找到目标摄像头")

    def rpc(self, method: str, params: list[Any]) -> Any:
        payload = json.dumps(
            {"id": 1, "method": method, "params": params},
            separators=(",", ":"),
            ensure_ascii=False,
        )
        try:
            return self._cloud_request("/home/rpc/" + CONFIG["xiaomi_did"], payload)
        except Exception:
            logging.exception("小米 RPC 首次调用失败，准备重新登录后重试")
            with self._lock:
                self._ssecurity = None
                self._cookie_header = None
                self._login_at = 0.0
            return self._cloud_request("/home/rpc/" + CONFIG["xiaomi_did"], payload)

    def _read_pass_token(self) -> str:
        if CONFIG["xiaomi_pass_token"]:
            return CONFIG["xiaomi_pass_token"]
        with open(CONFIG["xiaomi_config"], "r", encoding="utf-8") as config_file:
            config_text = config_file.read()
        pattern = re.compile(
            r'^\s+"?'
            + re.escape(CONFIG["xiaomi_user_id"])
            + r'"?\s*:\s*(\S+)\s*$',
            re.M,
        )
        match = pattern.search(config_text)
        if not match:
            raise RuntimeError("go2rtc 配置中没有找到当前小米账号的 passToken")
        return match.group(1).strip("\"'")

    def _login(self) -> tuple[bytes, str]:
        with self._lock:
            if self._ssecurity and self._cookie_header and time.time() - self._login_at < 3600:
                return self._ssecurity, self._cookie_header

            pass_token = self._read_pass_token()
            cookie_jar = http.cookiejar.CookieJar()
            opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cookie_jar))
            login_url = (
                "https://account.xiaomi.com/pass/serviceLogin?_json=true&sid="
                + CONFIG["xiaomi_sid"]
            )
            request = urllib.request.Request(
                login_url,
                headers={
                    "Cookie": f"userId={CONFIG['xiaomi_user_id']}; passToken={pass_token}",
                    "User-Agent": CONFIG["xiaomi_user_agent"],
                },
            )
            login_data = self._read_login_response(opener.open(request, timeout=20))
            ssecurity = base64.b64decode(login_data["ssecurity"])
            location = login_data.get("location", "")
            if not location:
                raise RuntimeError("小米登录响应缺少跳转地址")

            opener.open(
                urllib.request.Request(location, headers={"User-Agent": CONFIG["xiaomi_user_agent"]}),
                timeout=20,
            ).read()
            cookies = {cookie.name: cookie.value for cookie in cookie_jar}
            missing = [name for name in ["userId", "cUserId", "serviceToken"] if name not in cookies]
            if missing:
                raise RuntimeError("小米认证 Cookie 缺失: " + ",".join(missing))

            self._ssecurity = ssecurity
            self._cookie_header = "; ".join(
                f"{name}={cookies[name]}" for name in ["userId", "cUserId", "serviceToken"]
            )
            self._login_at = time.time()
            logging.info("小米云端登录成功，已缓存会话")
            return self._ssecurity, self._cookie_header

    def _cloud_request(self, api_path: str, payload: str) -> Any:
        ssecurity, cookie_header = self._login()
        nonce = self._gen_nonce()
        signed = self._signed_nonce(ssecurity, nonce)
        values = {"data": payload}
        values["rc4_hash__"] = self._signature("POST", api_path, values, signed)

        encrypted = {}
        for name, value in values.items():
            encrypted[name] = base64.b64encode(self._rc4_crypt(signed, value.encode())).decode()

        encrypted["signature"] = self._signature("POST", api_path, encrypted, signed)
        encrypted["_nonce"] = base64.b64encode(nonce).decode()

        request = urllib.request.Request(
            CONFIG["xiaomi_base_url"] + api_path,
            data=urllib.parse.urlencode(encrypted).encode(),
            headers={
                "Cookie": cookie_header,
                "Content-Type": "application/x-www-form-urlencoded",
                "User-Agent": CONFIG["xiaomi_user_agent"],
            },
        )
        response = urllib.request.urlopen(request, timeout=20).read()
        decoded = json.loads(self._rc4_crypt(signed, base64.b64decode(response)))
        if decoded.get("code") != 0:
            raise RuntimeError(json.dumps(decoded, ensure_ascii=False))
        return decoded.get("result")

    @staticmethod
    def _read_login_response(response: Any) -> dict[str, Any]:
        raw_body = response.read()
        prefix = b"&&&START&&&"
        if not raw_body.startswith(prefix):
            raise RuntimeError(raw_body.decode("utf-8", "replace"))
        return json.loads(raw_body[len(prefix) :])

    @staticmethod
    def _rc4_crypt(key: bytes, payload: bytes) -> bytes:
        state = list(range(256))
        pointer = 0
        key_len = len(key)
        for index in range(256):
            pointer = (pointer + state[index] + key[index % key_len]) & 0xFF
            state[index], state[pointer] = state[pointer], state[index]

        i = 0
        j = 0

        def next_byte() -> int:
            nonlocal i, j
            i = (i + 1) & 0xFF
            j = (j + state[i]) & 0xFF
            state[i], state[j] = state[j], state[i]
            return state[(state[i] + state[j]) & 0xFF]

        for _ in range(1024):
            next_byte()

        return bytes(byte ^ next_byte() for byte in payload)

    @staticmethod
    def _gen_nonce() -> bytes:
        head = bytes(random.getrandbits(8) for _ in range(8))
        minute = int(time.time()) // 60
        return head + struct.pack(">I", minute)

    @staticmethod
    def _signed_nonce(ssecurity: bytes, nonce: bytes) -> bytes:
        return hashlib.sha256(ssecurity + nonce).digest()

    @staticmethod
    def _signature(method: str, api_path: str, values: dict[str, str], signed: bytes) -> str:
        text = method + "&" + api_path + "&data=" + values["data"]
        if "rc4_hash__" in values:
            text += "&rc4_hash__=" + values["rc4_hash__"]
        text += "&" + base64.b64encode(signed).decode()
        return base64.b64encode(hashlib.sha1(text.encode()).digest()).decode()


class LocalMiioPtzClient:
    """通过局域网 miIO 协议控制 chuangmi.camera.029a02 云台。"""

    def __init__(self, cloud_client: XiaomiCloudClient) -> None:
        self.cloud_client = cloud_client
        self._lock = threading.Lock()
        self._token: bytes | None = None
        self._token_at = 0.0
        self._message_id = int(time.time()) % 9000

    def move(self, direction: str) -> Any:
        operation = PTZ_OPERATIONS.get(direction)
        if not operation:
            raise ValueError(f"不支持的方向: {direction}")
        return self._send_set_motor(operation)

    def calibrate(self) -> Any:
        return self._send_set_motor(PTZ_CALIBRATE_OPERATION)

    def _send_set_motor(self, operation: int) -> Any:
        return self._send("set_motor", {"operation": operation})

    def _send(self, method: str, params: Any) -> Any:
        with self._lock:
            self._message_id += 1
            if self._message_id >= 9999:
                self._message_id = 1
            message_id = self._message_id
            token = self._local_token()
            device_id, timestamp = self._discover()
            payload = {"id": message_id, "method": method, "params": params}
            ciphertext = self._encrypt(payload, token)
            header = (
                b"\x21\x31"
                + struct.pack(">H", 32 + len(ciphertext))
                + b"\x00\x00\x00\x00"
                + device_id
                + struct.pack(">I", timestamp + 1)
            )
            packet = header + hashlib.md5(header + token + ciphertext).digest() + ciphertext

            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.settimeout(CONFIG["miio_timeout"])
            try:
                sock.sendto(packet, (CONFIG["xiaomi_local_ip"], 54321))
                data, _ = sock.recvfrom(4096)
            finally:
                sock.close()

            response = self._decrypt(data[32:], token)
            if "error" in response:
                raise RuntimeError(json.dumps(response["error"], ensure_ascii=False))
            return response.get("result")

    def _local_token(self) -> bytes:
        if self._token and time.time() - self._token_at < 3600:
            return self._token
        token = bytes.fromhex(self.cloud_client.local_miio_token())
        self._token = token
        self._token_at = time.time()
        logging.info("已刷新摄像头本地 miIO token")
        return token

    def _discover(self) -> tuple[bytes, int]:
        hello = bytes.fromhex("21310020ffffffffffffffffffffffffffffffffffffffffffffffffffffffff")
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.settimeout(CONFIG["miio_timeout"])
        try:
            for _ in range(3):
                sock.sendto(hello, (CONFIG["xiaomi_local_ip"], 54321))
            data, _ = sock.recvfrom(1024)
        finally:
            sock.close()
        if len(data) < 32 or data[:2] != b"\x21\x31":
            raise RuntimeError("摄像头 miIO 握手响应无效")
        return data[8:12], struct.unpack(">I", data[12:16])[0]

    @staticmethod
    def _key_iv(token: bytes) -> tuple[bytes, bytes]:
        key = hashlib.md5(token).digest()
        iv = hashlib.md5(key + token).digest()
        return key, iv

    def _encrypt(self, payload: dict[str, Any], token: bytes) -> bytes:
        raw = json.dumps(payload, separators=(",", ":")).encode() + b"\x00"
        padder = padding.PKCS7(128).padder()
        padded = padder.update(raw) + padder.finalize()
        key, iv = self._key_iv(token)
        encryptor = Cipher(
            algorithms.AES(key),
            modes.CBC(iv),
            backend=default_backend(),
        ).encryptor()
        return encryptor.update(padded) + encryptor.finalize()

    def _decrypt(self, ciphertext: bytes, token: bytes) -> dict[str, Any]:
        key, iv = self._key_iv(token)
        decryptor = Cipher(
            algorithms.AES(key),
            modes.CBC(iv),
            backend=default_backend(),
        ).decryptor()
        padded = decryptor.update(ciphertext) + decryptor.finalize()
        unpadder = padding.PKCS7(128).unpadder()
        raw = unpadder.update(padded) + unpadder.finalize()
        return json.loads(raw.rstrip(b"\x00").decode())


class OnvifService:
    def __init__(self, ptz_client: LocalMiioPtzClient) -> None:
        self.ptz_client = ptz_client
        self._last_ptz_error: Exception | None = None
        self._ptz_error_lock = threading.Lock()
        self._async_move_lock = threading.Lock()
        self._async_move_event = threading.Event()
        self._pending_direction: str | None = None
        self._async_worker: threading.Thread | None = None

    def handle(self, action: str, root: ET.Element) -> str:
        handlers = {
            "GetCapabilities": self._get_capabilities,
            "GetDeviceInformation": self._get_device_information,
            "GetServices": self._get_services,
            "GetScopes": self._get_scopes,
            "GetSystemDateAndTime": self._get_system_date_and_time,
            "GetProfiles": self._get_profiles,
            "GetProfile": self._get_profiles,
            "GetStreamUri": self._get_stream_uri,
            "GetSnapshotUri": self._get_snapshot_uri,
            "GetVideoSources": self._get_video_sources,
            "GetVideoSourceConfigurations": self._get_video_source_configurations,
            "GetVideoEncoderConfigurations": self._get_video_encoder_configurations,
            "GetConfigurations": self._get_ptz_configurations,
            "GetConfiguration": self._get_ptz_configuration,
            "GetNodes": self._get_ptz_nodes,
            "GetNode": self._get_ptz_nodes,
            "GetStatus": self._get_ptz_status,
            "GetPresets": self._get_presets,
            "ContinuousMove": self._continuous_move,
            "RelativeMove": self._relative_move,
            "AbsoluteMove": self._ack_ptz_action,
            "Stop": self._stop,
        }
        handler = handlers.get(action)
        if not handler:
            logging.warning("未实现的 ONVIF 动作: %s", action)
            return self._fault(action, "ActionNotSupported", "当前 Bridge 未实现该 ONVIF 动作")
        return handler(root)

    def _get_capabilities(self, _: ET.Element) -> str:
        body = f"""
<tds:GetCapabilitiesResponse>
  <tds:Capabilities>
    <tt:Device>
      <tt:XAddr>{XADDR_BASE}/device_service</tt:XAddr>
      <tt:Network><tt:IPFilter>false</tt:IPFilter><tt:ZeroConfiguration>false</tt:ZeroConfiguration><tt:IPVersion6>false</tt:IPVersion6><tt:DynDNS>false</tt:DynDNS></tt:Network>
      <tt:System><tt:DiscoveryResolve>false</tt:DiscoveryResolve><tt:DiscoveryBye>false</tt:DiscoveryBye><tt:RemoteDiscovery>false</tt:RemoteDiscovery><tt:SystemBackup>false</tt:SystemBackup><tt:SystemLogging>false</tt:SystemLogging><tt:FirmwareUpgrade>false</tt:FirmwareUpgrade></tt:System>
      <tt:Security><tt:TLS1.1>false</tt:TLS1.1><tt:TLS1.2>false</tt:TLS1.2><tt:OnboardKeyGeneration>false</tt:OnboardKeyGeneration><tt:AccessPolicyConfig>false</tt:AccessPolicyConfig><tt:X.509Token>false</tt:X.509Token><tt:SAMLToken>false</tt:SAMLToken><tt:KerberosToken>false</tt:KerberosToken><tt:RELToken>false</tt:RELToken></tt:Security>
    </tt:Device>
    <tt:Media>
      <tt:XAddr>{XADDR_BASE}/media_service</tt:XAddr>
      <tt:StreamingCapabilities><tt:RTPMulticast>false</tt:RTPMulticast><tt:RTP_TCP>true</tt:RTP_TCP><tt:RTP_RTSP_TCP>true</tt:RTP_RTSP_TCP></tt:StreamingCapabilities>
    </tt:Media>
    <tt:PTZ><tt:XAddr>{XADDR_BASE}/ptz_service</tt:XAddr></tt:PTZ>
  </tds:Capabilities>
</tds:GetCapabilitiesResponse>"""
        return soap(body)

    def _get_device_information(self, _: ET.Element) -> str:
        body = f"""
<tds:GetDeviceInformationResponse>
  <tds:Manufacturer>Xiaomi</tds:Manufacturer>
  <tds:Model>{xml_escape(CONFIG["model"])}</tds:Model>
  <tds:FirmwareVersion>{xml_escape(CONFIG["firmware"])}</tds:FirmwareVersion>
  <tds:SerialNumber>{xml_escape(CONFIG["serial"])}</tds:SerialNumber>
  <tds:HardwareId>{xml_escape(CONFIG["model"])}</tds:HardwareId>
</tds:GetDeviceInformationResponse>"""
        return soap(body)

    def _get_services(self, _: ET.Element) -> str:
        body = f"""
<tds:GetServicesResponse>
  {service_block(DEVICE_NS, XADDR_BASE + "/device_service")}
  {service_block(MEDIA_NS, XADDR_BASE + "/media_service")}
  {service_block(PTZ_NS, XADDR_BASE + "/ptz_service")}
</tds:GetServicesResponse>"""
        return soap(body)

    def _get_scopes(self, _: ET.Element) -> str:
        name = urllib.parse.quote(CONFIG["device_name"])
        body = f"""
<tds:GetScopesResponse>
  <tds:Scopes><tt:ScopeDef>Fixed</tt:ScopeDef><tt:ScopeItem>onvif://www.onvif.org/name/{name}</tt:ScopeItem></tds:Scopes>
  <tds:Scopes><tt:ScopeDef>Fixed</tt:ScopeDef><tt:ScopeItem>onvif://www.onvif.org/Profile/Streaming</tt:ScopeItem></tds:Scopes>
  <tds:Scopes><tt:ScopeDef>Fixed</tt:ScopeDef><tt:ScopeItem>onvif://www.onvif.org/Profile/PTZ</tt:ScopeItem></tds:Scopes>
</tds:GetScopesResponse>"""
        return soap(body)

    def _get_system_date_and_time(self, _: ET.Element) -> str:
        now = datetime.now(timezone.utc)
        body = f"""
<tds:GetSystemDateAndTimeResponse>
  <tds:SystemDateAndTime>
    <tt:DateTimeType>NTP</tt:DateTimeType>
    <tt:DaylightSavings>false</tt:DaylightSavings>
    <tt:TimeZone><tt:TZ>UTC</tt:TZ></tt:TimeZone>
    <tt:UTCDateTime>
      <tt:Time><tt:Hour>{now.hour}</tt:Hour><tt:Minute>{now.minute}</tt:Minute><tt:Second>{now.second}</tt:Second></tt:Time>
      <tt:Date><tt:Year>{now.year}</tt:Year><tt:Month>{now.month}</tt:Month><tt:Day>{now.day}</tt:Day></tt:Date>
    </tt:UTCDateTime>
  </tds:SystemDateAndTime>
</tds:GetSystemDateAndTimeResponse>"""
        return soap(body)

    def _get_profiles(self, _: ET.Element) -> str:
        body = f"""
<trt:GetProfilesResponse>
  {profile_block()}
</trt:GetProfilesResponse>"""
        return soap(body)

    def _get_stream_uri(self, _: ET.Element) -> str:
        body = f"""
<trt:GetStreamUriResponse>
  <trt:MediaUri>
    <tt:Uri>{xml_escape(CONFIG["rtsp_url"])}</tt:Uri>
    <tt:InvalidAfterConnect>false</tt:InvalidAfterConnect>
    <tt:InvalidAfterReboot>false</tt:InvalidAfterReboot>
    <tt:Timeout>PT0S</tt:Timeout>
  </trt:MediaUri>
</trt:GetStreamUriResponse>"""
        return soap(body)

    def _get_snapshot_uri(self, _: ET.Element) -> str:
        body = f"""
<trt:GetSnapshotUriResponse>
  <trt:MediaUri>
    <tt:Uri>{xml_escape(CONFIG["snapshot_url"])}</tt:Uri>
    <tt:InvalidAfterConnect>false</tt:InvalidAfterConnect>
    <tt:InvalidAfterReboot>false</tt:InvalidAfterReboot>
    <tt:Timeout>PT0S</tt:Timeout>
  </trt:MediaUri>
</trt:GetSnapshotUriResponse>"""
        return soap(body)

    def _get_video_sources(self, _: ET.Element) -> str:
        body = """
<trt:GetVideoSourcesResponse>
  <trt:VideoSources token="vsrc_1">
    <tt:Framerate>20</tt:Framerate>
    <tt:Resolution><tt:Width>2304</tt:Width><tt:Height>1296</tt:Height></tt:Resolution>
  </trt:VideoSources>
</trt:GetVideoSourcesResponse>"""
        return soap(body)

    def _get_video_source_configurations(self, _: ET.Element) -> str:
        body = """
<trt:GetVideoSourceConfigurationsResponse>
  <trt:Configurations token="vsrc_cfg_1">
    <tt:Name>VideoSource</tt:Name><tt:UseCount>1</tt:UseCount><tt:SourceToken>vsrc_1</tt:SourceToken>
    <tt:Bounds x="0" y="0" width="2304" height="1296"/>
  </trt:Configurations>
</trt:GetVideoSourceConfigurationsResponse>"""
        return soap(body)

    def _get_video_encoder_configurations(self, _: ET.Element) -> str:
        body = """
<trt:GetVideoEncoderConfigurationsResponse>
  <trt:Configurations token="venc_1">
    <tt:Name>H265</tt:Name><tt:UseCount>1</tt:UseCount><tt:Encoding>H265</tt:Encoding>
    <tt:Resolution><tt:Width>2304</tt:Width><tt:Height>1296</tt:Height></tt:Resolution>
    <tt:Quality>5</tt:Quality>
    <tt:RateControl><tt:FrameRateLimit>20</tt:FrameRateLimit><tt:EncodingInterval>1</tt:EncodingInterval><tt:BitrateLimit>4096</tt:BitrateLimit></tt:RateControl>
    <tt:Multicast><tt:Address><tt:Type>IPv4</tt:Type><tt:IPv4Address>0.0.0.0</tt:IPv4Address></tt:Address><tt:Port>0</tt:Port><tt:TTL>1</tt:TTL><tt:AutoStart>false</tt:AutoStart></tt:Multicast>
    <tt:SessionTimeout>PT60S</tt:SessionTimeout>
  </trt:Configurations>
</trt:GetVideoEncoderConfigurationsResponse>"""
        return soap(body)

    def _get_ptz_configurations(self, _: ET.Element) -> str:
        body = f"""
<tptz:GetConfigurationsResponse>
  {ptz_configuration_block()}
</tptz:GetConfigurationsResponse>"""
        return soap(body)

    def _get_ptz_configuration(self, _: ET.Element) -> str:
        body = f"""
<tptz:GetConfigurationResponse>
  {ptz_configuration_block()}
</tptz:GetConfigurationResponse>"""
        return soap(body)

    def _get_ptz_nodes(self, _: ET.Element) -> str:
        body = f"""
<tptz:GetNodesResponse>
  {ptz_node_block()}
</tptz:GetNodesResponse>"""
        return soap(body)

    def _get_ptz_status(self, _: ET.Element) -> str:
        utc_time = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        body = f"""
<tptz:GetStatusResponse>
  <tptz:PTZStatus>
    <tt:Position><tt:PanTilt x="0" y="0" space="http://www.onvif.org/ver10/tptz/PanTiltSpaces/PositionGenericSpace"/></tt:Position>
    <tt:MoveStatus><tt:PanTilt>IDLE</tt:PanTilt></tt:MoveStatus>
    <tt:UtcTime>{utc_time}</tt:UtcTime>
  </tptz:PTZStatus>
</tptz:GetStatusResponse>"""
        return soap(body)

    def _get_presets(self, _: ET.Element) -> str:
        return soap("<tptz:GetPresetsResponse/>")

    def _continuous_move(self, root: ET.Element) -> str:
        direction = extract_direction(root)
        if direction:
            self._move(direction, "ContinuousMove")
        return soap("<tptz:ContinuousMoveResponse/>")

    def _relative_move(self, root: ET.Element) -> str:
        direction = extract_direction(root)
        if direction:
            self._move(direction, "RelativeMove")
        return soap("<tptz:RelativeMoveResponse/>")

    def _ack_ptz_action(self, _: ET.Element) -> str:
        return soap("<tptz:AbsoluteMoveResponse/>")

    def _stop(self, _: ET.Element) -> str:
        logging.info("收到 PTZ Stop，小米 set_motor 是步进动作，此处不额外发送停止指令")
        return soap("<tptz:StopResponse/>")

    def _move(self, direction: str, source: str) -> None:
        logging.info("ONVIF %s -> 小米云台 %s operation=%s", source, direction, PTZ_OPERATIONS.get(direction))
        if CONFIG["ptz_async"]:
            self._enqueue_async_move(direction)
            return
        self._move_sync(direction)

    def _enqueue_async_move(self, direction: str) -> None:
        with self._async_move_lock:
            self._pending_direction = direction
            if self._async_worker is None or not self._async_worker.is_alive():
                self._async_worker = threading.Thread(
                    target=self._async_move_loop,
                    name="xiaomi-ptz-worker",
                    daemon=True,
                )
                self._async_worker.start()
            self._async_move_event.set()

    def _async_move_loop(self) -> None:
        while True:
            self._async_move_event.wait()
            with self._async_move_lock:
                direction = self._pending_direction
                self._pending_direction = None
                self._async_move_event.clear()
            if direction is None:
                continue
            self._move_sync(direction)

    def _move_sync(self, direction: str) -> None:
        try:
            result = self.ptz_client.move(direction)
            logging.info("小米云台 %s 调用完成: %s", direction, result)
            with self._ptz_error_lock:
                self._last_ptz_error = None
        except Exception as exc:
            logging.exception("小米云台 %s 调用失败", direction)
            with self._ptz_error_lock:
                self._last_ptz_error = exc

    def calibrate(self) -> Any:
        logging.info("HTTP 调试接口 -> 小米云台校准 operation=5")
        return self.ptz_client.calibrate()

    @staticmethod
    def _fault(action: str, code: str, reason: str) -> str:
        body = f"""
<s:Fault>
  <s:Code><s:Value>s:Sender</s:Value><s:Subcode><s:Value>{xml_escape(code)}</s:Value></s:Subcode></s:Code>
  <s:Reason><s:Text xml:lang="zh-CN">{xml_escape(reason)}: {xml_escape(action)}</s:Text></s:Reason>
</s:Fault>"""
        return soap(body)


class RequestHandler(BaseHTTPRequestHandler):
    server_version = "XiaomiOnvifPtzBridge/1.0"

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/health":
            self._send_json({"ok": True, "device": CONFIG["device_name"], "rtsp": CONFIG["rtsp_url"]})
            return
        if parsed.path == "/ptz/calibrate":
            try:
                result = self.server.service.calibrate()  # type: ignore[attr-defined]
                self._send_json({"ok": True, "operation": PTZ_CALIBRATE_OPERATION, "result": result})
            except Exception as exc:
                logging.exception("PTZ calibrate 调用失败")
                self._send_json({"ok": False, "error": str(exc)})
            return
        if parsed.path == "/ptz/reset":
            self._send_json(
                {
                    "ok": False,
                    "error": "operation=5 是云台校准，不是回位；如需校准请调用 /ptz/calibrate",
                },
                HTTPStatus.GONE,
            )
            return
        if parsed.path.startswith("/ptz/"):
            direction = parsed.path.rsplit("/", 1)[-1]
            self.server.service._move(direction, "ManualHttp")  # type: ignore[attr-defined]
            self._send_json({"ok": True, "direction": direction})
            return
        self.send_error(HTTPStatus.NOT_FOUND, "Not Found")

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0"))
        payload = self.rfile.read(length)
        try:
            root = ET.fromstring(payload)
            action = detect_action(root, self.headers.get("SOAPAction", ""))
            response = self.server.service.handle(action, root)  # type: ignore[attr-defined]
            logging.info("ONVIF %s -> 200", action)
            self._send_xml(response)
        except Exception as exc:
            logging.exception("处理 ONVIF 请求失败")
            self._send_xml(OnvifService._fault("Unknown", "InvalidRequest", str(exc)), HTTPStatus.BAD_REQUEST)

    def log_message(self, fmt: str, *args: Any) -> None:
        logging.info("%s - " + fmt, self.client_address[0], *args)

    def _send_json(self, data: dict[str, Any], status: HTTPStatus = HTTPStatus.OK) -> None:
        body = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_xml(self, text: str, status: HTTPStatus = HTTPStatus.OK) -> None:
        body = text.encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/soap+xml; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def detect_action(root: ET.Element, soap_action: str) -> str:
    if soap_action:
        cleaned = soap_action.strip().strip('"')
        if "#" in cleaned:
            return cleaned.rsplit("#", 1)[-1]
        if "/" in cleaned:
            return cleaned.rsplit("/", 1)[-1]
        return cleaned

    body = first_child(root, "Body")
    if body is None:
        raise ValueError("SOAP Body 不存在")
    action_node = next(iter(list(body)), None)
    if action_node is None:
        raise ValueError("SOAP Body 为空")
    return local_name(action_node.tag)


def extract_direction(root: ET.Element) -> str | None:
    pan_tilt = find_first(root, "PanTilt")
    if pan_tilt is None:
        return None
    x = float(pan_tilt.attrib.get("x", "0") or "0")
    y = float(pan_tilt.attrib.get("y", "0") or "0")
    if abs(x) < 0.01 and abs(y) < 0.01:
        return None
    if abs(x) >= abs(y):
        return "right" if x > 0 else "left"
    return "up" if y > 0 else "down"


def first_child(root: ET.Element, wanted: str) -> ET.Element | None:
    for child in root:
        if local_name(child.tag) == wanted:
            return child
    return None


def find_first(root: ET.Element, wanted: str) -> ET.Element | None:
    for node in root.iter():
        if local_name(node.tag) == wanted:
            return node
    return None


def local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def xml_escape(text: str) -> str:
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&apos;")
    )


def soap(body: str) -> str:
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<s:Envelope xmlns:s="{SOAP12_NS}" xmlns:tds="{DEVICE_NS}" xmlns:trt="{MEDIA_NS}" xmlns:tptz="{PTZ_NS}" xmlns:tt="{SCHEMA_NS}" xmlns:wsa="{WSA_NS}">
  <s:Header>
    <wsa:MessageID>urn:uuid:{uuid.uuid4()}</wsa:MessageID>
  </s:Header>
  <s:Body>{body}
  </s:Body>
</s:Envelope>"""


def service_block(namespace: str, xaddr: str) -> str:
    return f"""
<tds:Service>
  <tds:Namespace>{namespace}</tds:Namespace>
  <tds:XAddr>{xaddr}</tds:XAddr>
  <tds:Version><tt:Major>2</tt:Major><tt:Minor>0</tt:Minor></tds:Version>
</tds:Service>"""


def profile_block() -> str:
    return f"""
<trt:Profiles token="{CONFIG["profile_token"]}" fixed="true">
  <tt:Name>{xml_escape(CONFIG["device_name"])}</tt:Name>
  <tt:VideoSourceConfiguration token="vsrc_cfg_1">
    <tt:Name>VideoSource</tt:Name><tt:UseCount>1</tt:UseCount><tt:SourceToken>vsrc_1</tt:SourceToken>
    <tt:Bounds x="0" y="0" width="2304" height="1296"/>
  </tt:VideoSourceConfiguration>
  <tt:VideoEncoderConfiguration token="venc_1">
    <tt:Name>H265</tt:Name><tt:UseCount>1</tt:UseCount><tt:Encoding>H265</tt:Encoding>
    <tt:Resolution><tt:Width>2304</tt:Width><tt:Height>1296</tt:Height></tt:Resolution>
    <tt:Quality>5</tt:Quality>
    <tt:RateControl><tt:FrameRateLimit>20</tt:FrameRateLimit><tt:EncodingInterval>1</tt:EncodingInterval><tt:BitrateLimit>4096</tt:BitrateLimit></tt:RateControl>
    <tt:Multicast><tt:Address><tt:Type>IPv4</tt:Type><tt:IPv4Address>0.0.0.0</tt:IPv4Address></tt:Address><tt:Port>0</tt:Port><tt:TTL>1</tt:TTL><tt:AutoStart>false</tt:AutoStart></tt:Multicast>
    <tt:SessionTimeout>PT60S</tt:SessionTimeout>
  </tt:VideoEncoderConfiguration>
  {ptz_configuration_block()}
</trt:Profiles>"""


def ptz_configuration_block() -> str:
    return """
<tt:PTZConfiguration token="ptz_cfg_1">
  <tt:Name>PTZ</tt:Name><tt:UseCount>1</tt:UseCount><tt:NodeToken>ptz_node_1</tt:NodeToken>
  <tt:DefaultContinuousPanTiltVelocitySpace>http://www.onvif.org/ver10/tptz/PanTiltSpaces/VelocityGenericSpace</tt:DefaultContinuousPanTiltVelocitySpace>
  <tt:DefaultPTZTimeout>PT1S</tt:DefaultPTZTimeout>
  <tt:PanTiltLimits>
    <tt:Range>
      <tt:URI>http://www.onvif.org/ver10/tptz/PanTiltSpaces/PositionGenericSpace</tt:URI>
      <tt:XRange><tt:Min>-1</tt:Min><tt:Max>1</tt:Max></tt:XRange>
      <tt:YRange><tt:Min>-1</tt:Min><tt:Max>1</tt:Max></tt:YRange>
    </tt:Range>
  </tt:PanTiltLimits>
</tt:PTZConfiguration>"""


def ptz_node_block() -> str:
    return """
<tptz:PTZNode token="ptz_node_1">
  <tt:Name>PTZNode</tt:Name>
  <tt:SupportedPTZSpaces>
    <tt:ContinuousPanTiltVelocitySpace>
      <tt:URI>http://www.onvif.org/ver10/tptz/PanTiltSpaces/VelocityGenericSpace</tt:URI>
      <tt:XRange><tt:Min>-1</tt:Min><tt:Max>1</tt:Max></tt:XRange>
      <tt:YRange><tt:Min>-1</tt:Min><tt:Max>1</tt:Max></tt:YRange>
    </tt:ContinuousPanTiltVelocitySpace>
    <tt:RelativePanTiltTranslationSpace>
      <tt:URI>http://www.onvif.org/ver10/tptz/PanTiltSpaces/TranslationGenericSpace</tt:URI>
      <tt:XRange><tt:Min>-1</tt:Min><tt:Max>1</tt:Max></tt:XRange>
      <tt:YRange><tt:Min>-1</tt:Min><tt:Max>1</tt:Max></tt:YRange>
    </tt:RelativePanTiltTranslationSpace>
  </tt:SupportedPTZSpaces>
  <tt:MaximumNumberOfPresets>0</tt:MaximumNumberOfPresets>
  <tt:HomeSupported>false</tt:HomeSupported>
</tptz:PTZNode>"""


def main() -> None:
    log_dir = env("LOG_DIR", "/app/logs")
    os.makedirs(log_dir, exist_ok=True)
    log_file = os.path.join(log_dir, "bridge.log")

    logging.basicConfig(
        level=os.environ.get("LOG_LEVEL", "INFO"),
        format="%(asctime)s %(levelname)s %(message)s",
        handlers=[
            logging.StreamHandler(),
            logging.FileHandler(log_file, encoding="utf-8"),
        ],
    )
    cloud_client = XiaomiCloudClient()
    ptz_client = LocalMiioPtzClient(cloud_client)
    service = OnvifService(ptz_client)
    server = ThreadingHTTPServer((CONFIG["listen_host"], CONFIG["http_port"]), RequestHandler)
    server.service = service  # type: ignore[attr-defined]
    logging.info(
        "ONVIF PTZ Bridge 启动: http://%s:%s/onvif/device_service -> %s",
        CONFIG["public_host"],
        CONFIG["http_port"],
        CONFIG["rtsp_url"],
    )
    server.serve_forever()


if __name__ == "__main__":
    main()

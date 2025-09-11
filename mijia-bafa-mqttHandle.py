import logging
import socket
import sys
import time
from typing import Any, Dict, Optional, Tuple

import paho.mqtt.client as mqtt
import paramiko
import requests
from pythonping import ping

# 配置信息（可通过命令行参数或直接修改）
CONFIG = {
    "api_key": "96ad7501a4644faebdfd7d49b32e7691",
    "topics": ["asus006", "win006", "util006"],
    "broker": "bemfa.com",
    "port": 9501,  # 非加密端口
    "qos": 1,  # 服务质量等级
    "win_mac": "00:D8:61:2E:D8:5A",
    "win_ip": "192.168.4.10",
    "win_account": "yftpaper@gmail.com",
    "win_password": "MicrosoftDmm@710.?",
    "asus_ip": "192.168.4.7",
    "asus_account": "root",
    "asus_password": "Paper233",
    "pushdeer_url": "https://api2.pushdeer.com/message/push?pushkey=PDU36608TEciLnFcq7KdPMwZlZXRq6pXgP6WI6o8d&text="
}

is_running = False
logging.basicConfig(level=logging.INFO)  # 必须设置，否则默认只显示 WARNING 及以上


# 连接成功回调（最新版本签名）
def on_connect(
        client: mqtt.Client,
        userdata: Any,
        flags: Dict[str, int],
        reason_code: mqtt.ReasonCodes,
        properties: Optional[mqtt.Properties] = None
) -> None:
    """连接成功回调函数"""
    logging.info(f"connect result: {reason_code}")
    if reason_code == 0:
        # 订阅多个主题
        topics = [(topic, CONFIG["qos"]) for topic in CONFIG["topics"]]
        result, mid = client.subscribe(topics)
        if result == mqtt.MQTT_ERR_SUCCESS:
            logging.info(f"subscribe topics: {', '.join(CONFIG['topics'])} (QoS {CONFIG['qos']})")
        else:
            logging.info(f"subscribe fail,error code: {result}")
    else:
        logging.info(f"connect fail，reason code: {reason_code}")


# 订阅成功回调
def on_subscribe(
        client: mqtt.Client,
        userdata: Any,
        mid: int,
        granted_qos: Tuple[int],
        properties: Optional[mqtt.Properties] = None
) -> None:
    """订阅成功回调函数"""
    logging.info(f"subscribe confirm (MID: {mid}): QoS={granted_qos}")


# 连接丢失回调
def on_disconnect(
        client: mqtt.Client,
        userdata: Any,
        reason_code: int,
        properties: Optional[mqtt.Properties] = None
) -> None:
    """连接丢失回调函数"""
    logging.info(f"disconnect，reason code: {reason_code}")
    if reason_code != 0:
        logging.info("try again...")


# 发布消息
def publish_message(
        client: mqtt.Client,
        topic: str,
        message: str,
        qos: int = 1
) -> Tuple[bool, int]:
    """发布消息到指定MQTT主题"""
    result = client.publish(topic, message, qos=qos)
    status = result[0]
    if status == mqtt.MQTT_ERR_SUCCESS:
        logging.info(f"message '{message}' push to topic {topic} (QoS {qos})")
        return True, result[1]
    else:
        logging.info(f"push fail，error code: {status}")
        return False, result[1]


# 收到消息回调（最新版本签名）
def on_message(
        client: mqtt.Client,
        userdata: Any,
        msg: mqtt.MQTTMessage
) -> None:
    """收到消息回调函数"""
    try:
        payload = msg.payload.decode("utf-8")
        logging.info(f"from {msg.topic} message: {payload}")
        handle_message(msg.topic, payload)
    except UnicodeDecodeError:
        logging.info(f"from {msg.topic} binary data (length: {len(msg.payload)})")


def setup_client() -> mqtt.Client:
    """配置并返回MQTT客户端"""
    client = mqtt.Client(client_id=CONFIG["api_key"])

    # 设置回调函数
    client.on_connect = on_connect
    client.on_message = on_message
    client.on_disconnect = on_disconnect
    client.on_subscribe = on_subscribe

    # 设置连接参数
    client.reconnect_delay_set(min_delay=5, max_delay=60)  # 自动重连

    return client


def main() -> int:
    """程序主函数"""
    # 解析命令行参数
    if len(sys.argv) > 1:
        CONFIG["api_key"] = sys.argv[1]
    if len(sys.argv) > 2:
        # 多个主题用逗号分隔
        CONFIG["topics"] = sys.argv[2].split(',')
    if len(sys.argv) > 3:
        try:
            CONFIG["qos"] = int(sys.argv[4])
        except ValueError:
            logging.info("invalid QoS value,use default 1")

    logging.info(f"connected {CONFIG['broker']}:{CONFIG['port']}")
    logging.info(f"subscribed: {', '.join(CONFIG['topics'])}")

    # 创建并配置客户端
    client = setup_client()

    # 连接服务器
    try:
        client.connect(CONFIG["broker"], CONFIG["port"], 60)
        logging.info(f"connecting {CONFIG['broker']}:{CONFIG['port']}...")
        # 启动网络循环
        client.loop_forever()
    except Exception as e:
        logging.info(f"connect exception: {e}")
        return 1
    finally:
        client.loop_stop()
        client.disconnect()


def handle_message(topic: str, payload: str):
    global is_running
    if is_running:
        logging.info("procedure is running")
        return
    is_running = True
    try:
        if topic == "win006" and payload == "on":
            retry_task(condition=condition_win_ping, call=call_win_wake, push_url=f'{CONFIG["pushdeer_url"]}电脑开机')
        elif topic == "win006" and payload == "off":
            retry_task(condition=condition_win_not_ping, call=call_win_shutdown,
                       push_url=f'{CONFIG["pushdeer_url"]}电脑关机')
        elif topic == "asus006" and payload == "on" and ping_status(CONFIG["asus_ip"]):
            ssh_run_command(ip=CONFIG["asus_ip"],
                            username=CONFIG["asus_account"],
                            password=CONFIG["asus_password"],
                            command="sudo reboot")
        elif topic == "asus006" and payload == "off" and ping_status(CONFIG["asus_ip"]):
            ssh_run_command(ip=CONFIG["asus_ip"],
                            username=CONFIG["asus_account"],
                            password=CONFIG["asus_password"],
                            command="sudo shutdown -h now")
        elif topic == "util006" and payload == "on" and ping_status(CONFIG["asus_ip"]):
            requests.post('http://192.168.4.7:8080/life/daily/1')
        else:
            logging.info(f"not expect data: {topic},{payload}")
    finally:
        is_running = False


def condition_win_ping():
    return ping_status(CONFIG["win_ip"])


def condition_win_not_ping():
    return not ping_status(CONFIG["win_ip"])


def call_win_wake():
    wake_on_lan(mac_address=CONFIG["win_mac"])


def call_win_shutdown():
    ssh_run_command_for_win(ip=CONFIG["win_ip"],
                            username=CONFIG["win_account"],
                            password=CONFIG["win_password"],
                            command='shutdown -s -f -c "小爱将在10秒内关闭这个电脑" -t 10')


def retry_task(
        condition,  # 直接传入 condition 函数
        call,  # 直接传入 call 函数
        push_url,  # 消息推送url
        max_attempts=3,  # 最大尝试次数
        wait_time=30,  # 每次等待时间（秒）
):
    if condition():
        requests.post(f'{push_url}无需执行，当前机器已经是这个状态了~')
        logging.info("check pass，procedure not run")
        return

    attempt = 0
    while attempt < max_attempts:
        attempt += 1
        logging.info(f"try {attempt} time...")
        call()
        time.sleep(wait_time)
        if condition():
            requests.post(f'{push_url}执行成功，执行次数{attempt}')
            logging.info(f"check pass，procedure run {attempt} time")
            return
    requests.post(f'{push_url}执行失败，执行次数{attempt}')
    logging.info(f"try {attempt} time，procedure is fail")


def ssh_run_command(
        ip: str,
        username: str,
        password: str,
        command: str
) -> None:
    try:
        ssh = paramiko.SSHClient()
        ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        ssh.connect(hostname=ip,
                    port=22,
                    username=username,
                    password=password)
        stdin, stdout, stderr = ssh.exec_command(command)
        result = stdout.read().decode('utf-8')
        logging.info("execute command success")
        logging.info(result)
        ssh.close()
    except Exception as e:
        logging.info(f"execute command exception: {e}")


def ping_status(
        ip: str
) -> bool:
    logging.info("checking")
    ping_result = str(ping(ip, timeout=1, count=1))
    if 'Reply' in ping_result:
        return True
    elif 'timed out' in ping_result:
        return False


def ssh_run_command_for_win(
        ip: str,
        username: str,
        password: str,
        command: str
) -> None:
    try:
        # 老的 winrm 代码
        # session = winrm.Session(ip, auth=(username, password))
        # r = session.run_cmd(command, ['/all'])
        # logging.info("execute command success")
        # logging.info(r.std_out.decode())
        ssh = paramiko.SSHClient()
        ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        ssh.connect(hostname=ip,
                    port=22,
                    username=username,
                    password=password)
        stdin, stdout, stderr = ssh.exec_command(command)
        result = stdout.read().decode('gbk')
        logging.info("execute command success")
        logging.info(result)
        ssh.close()
    except Exception as e:
        logging.info(f"execute command exception: {e}")


def wake_on_lan(
        mac_address: str,
        broadcast_ip: str = '255.255.255.255',
        port: int = 9
) -> None:
    """
    发送网络唤醒魔术包

    参数:
        mac_address: 目标计算机的 MAC 地址，可以是带格式的（如 '00:11:22:33:44:55'）或原始字符串
        broadcast_ip: 广播 IP 地址，默认为 '255.255.255.255'
        port: 端口号，默认为 9（也可用 7）
    """
    # 处理 MAC 地址格式
    mac = mac_address.replace(':', '').replace('-', '').replace('.', '')

    # 验证 MAC 地址长度
    if len(mac) != 12:
        raise ValueError(f"无效的 MAC 地址: {mac_address}")

    try:
        # 解析 MAC 地址为字节
        mac_bytes = bytes.fromhex(mac)

        # 构建魔术包：6 字节的 0xFF，后面跟着 16 次重复的 MAC 地址
        magic_packet = b'\xff' * 6 + mac_bytes * 16

        # 创建 UDP 套接字并发送魔术包
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            sock.sendto(magic_packet, (broadcast_ip, port))

        logging.info(f"sent data to {mac_address}")

    except Exception as e:
        logging.info(f"send have error: {e}")


if __name__ == "__main__":
    sys.exit(main())

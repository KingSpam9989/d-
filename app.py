import asyncio
import json
import base64
import requests
import httpx
from flask import Flask, request, jsonify
from flask_cors import CORS
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad
from google.protobuf.json_format import MessageToJson
from google.protobuf.message import DecodeError

# Import protobuf 
import like_pb2
import like_count_pb2
import uid_generator_pb2
import FreeFire_pb2

MAIN_KEY = base64.b64decode('WWcmdGMlREV1aDYlWmNeOA==')
MAIN_IV = base64.b64decode('Nm95WkRyMjJFM3ljaGpNJQ==')
RELEASEVERSION = "OB50" # phiên bản đay nhé pot
USERAGENT = "Dalvik/2.1.0 (Linux; U; Android 13; CPH2095 Build/RKQ1.211119.001)"

DEFAULT_UID = "4455666" # thay UID guest khách ở đây pot
DEFAULT_PASS = "776433456" # thay pass guest khách ở đây 

app = Flask(__name__)
CORS(app)

def aes_cbc_encrypt(key: bytes, iv: bytes, plaintext: bytes) -> bytes:
    aes = AES.new(key, AES.MODE_CBC, iv)
    return aes.encrypt(pad(plaintext, AES.block_size))


def decode_protobuf(encoded_data: bytes, message_type):
    from google.protobuf import json_format
    instance = message_type()
    instance.ParseFromString(encoded_data)
    return json.loads(json_format.MessageToJson(instance))

def generate_jwt_token_sync(uid: str, password: str):
    
    url = "https://ffmconnect.live.gop.garenanow.com/oauth/guest/token/grant"
    payload = f"uid={uid}&password={password}&response_type=token&client_type=2&client_secret=2ee44819e9b4598845141067b281621874d0d5d7af9d8f7e00c1e54715b7d1e3&client_id=100067"
    headers = {
        'User-Agent': USERAGENT,
        'Connection': "Keep-Alive",
        'Accept-Encoding': "gzip",
        'Content-Type': "application/x-www-form-urlencoded"
    }

    with httpx.Client() as client:
        resp = client.post(url, data=payload, headers=headers)
        data = resp.json()
        token_val = data.get("access_token", "0")
        open_id = data.get("open_id", "0")

   
    body = json.dumps({
        "open_id": open_id,
        "open_id_type": "4",
        "login_token": token_val,
        "orign_platform_type": "4"
    })

    from google.protobuf import json_format
    login_req = FreeFire_pb2.LoginReq()
    json_format.ParseDict(json.loads(body), login_req)
    proto_bytes = login_req.SerializeToString()

    payload_enc = aes_cbc_encrypt(MAIN_KEY, MAIN_IV, proto_bytes)

    url = "https://loginbp.ggblueshark.com/MajorLogin"
    headers = {
        'User-Agent': USERAGENT,
        'Connection': "Keep-Alive",
        'Accept-Encoding': "gzip",
        'Content-Type': "application/octet-stream",
        'Expect': "100-continue",
        'X-Unity-Version': "2018.4.11f1",
        'X-GA': "v1 1",
        'ReleaseVersion': RELEASEVERSION
    }

    with httpx.Client() as client:
        resp = client.post(url, data=payload_enc, headers=headers)
        msg = decode_protobuf(resp.content, FreeFire_pb2.LoginRes)

        return {
            "accountId": msg.get("accountId", ""),
            "token": msg.get("token", ""),
            "ttl": msg.get("ttl", 0),
            "serverUrl": msg.get("serverUrl", ""),
        }

def create_protobuf(uid):
    message = uid_generator_pb2.uid_generator()
    message.saturn_ = int(uid)
    message.garena = 1
    return message.SerializeToString()


def enc(uid):
    protobuf_data = create_protobuf(uid)
    cipher = AES.new(MAIN_KEY, AES.MODE_CBC, MAIN_IV)
    padded = pad(protobuf_data, AES.block_size)
    encrypted_uid = cipher.encrypt(padded)
    return encrypted_uid.hex()


def make_request(encrypt, server_url, token):
    try:
        edata = bytes.fromhex(encrypt)
        headers = {
            'User-Agent': USERAGENT,
            'Connection': "Keep-Alive",
            'Accept-Encoding': "gzip",
            'Authorization': f"Bearer {token}",
            'Content-Type': "application/x-www-form-urlencoded",
            'Expect': "100-continue",
            'X-Unity-Version': "2018.4.11f1",
            'X-GA': "v1 1",
            'ReleaseVersion': RELEASEVERSION
        }
        url = server_url + "/GetPlayerPersonalShow"
        response = requests.post(url, data=edata, headers=headers, verify=False)
        binary = response.content
        items = like_count_pb2.Info()
        items.ParseFromString(binary)
        return items
    except Exception as e:
        app.logger.error(f"Error in make_request: {e}")
        return None


async def send_request(encrypted_uid, token, url):
    try:
        edata = bytes.fromhex(encrypted_uid)
        headers = {
            'User-Agent': USERAGENT,
            'Connection': "Keep-Alive",
            'Accept-Encoding': "gzip",
            'Authorization': f"Bearer {token}",
            'Content-Type': "application/x-www-form-urlencoded",
            'Expect': "100-continue",
            'X-Unity-Version': "2018.4.11f1",
            'X-GA': "v1 1",
            'ReleaseVersion': RELEASEVERSION
        }
        async with httpx.AsyncClient() as client:
            resp = await client.post(url, data=edata, headers=headers)
            return resp.status_code
    except Exception as e:
        app.logger.error(f"Exception in send_request: {e}")
        return None


async def send_multiple_requests(uid, server_url, token, url):
    encrypted_uid = enc(uid)
    tasks = [send_request(encrypted_uid, token, url) for _ in range(100)]  
    results = await asyncio.gather(*tasks, return_exceptions=True)
    return results

@app.route('/like', methods=['GET'])
def handle_requests():
    uid = request.args.get("uid")
    if not uid:
        return jsonify({"error": "UID is required"}), 400

    try:
        def process_request():
           
            token_data = generate_jwt_token_sync(DEFAULT_UID, DEFAULT_PASS)
            token = token_data["token"]
            server_url = token_data["serverUrl"]

            encrypted_uid = enc(uid)
            if encrypted_uid is None:
                raise Exception("Encryption of UID failed.")

            # Lấy số like trước
            before = make_request(encrypted_uid, server_url, token)
            jsone = MessageToJson(before)
            data_before = json.loads(jsone)
            before_like = int(data_before.get('AccountInfo', {}).get('Likes', 0))

            # Gửi like
            like_url = server_url + "/LikeProfile"
            asyncio.run(send_multiple_requests(uid, server_url, token, like_url))

            # Lấy số like sau
            after = make_request(encrypted_uid, server_url, token)
            jsone_after = MessageToJson(after)
            data_after = json.loads(jsone_after)
            after_like = int(data_after.get('AccountInfo', {}).get('Likes', 0))
            player_uid = int(data_after.get('AccountInfo', {}).get('UID', 0))
            player_name = str(data_after.get('AccountInfo', {}).get('PlayerNickname', ''))
            player_level = int(data_after.get('AccountInfo', {}).get('Level', 0))
            Region = str(data_after.get('AccountInfo', {}).get('region', ''))

            return {
                "LikesGivenByAPI": after_like - before_like,
                "LikesbeforeCommand": before_like,
                "LikesafterCommand": after_like,
                "PlayerNickname": player_name,
                "Region": Region,
                "PlayerLevel": player_level,
                "UID": player_uid,
                "status": 1 if after_like > before_like else 2
            }

        result = process_request()
        return jsonify(result)
    except Exception as e:
        return jsonify({"error": str(e)}), 500

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=True)
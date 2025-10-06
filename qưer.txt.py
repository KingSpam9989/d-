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


def decode_protobuf_safe(encoded_data: bytes, message_type):
    """
    Safely try to parse protobuf. On failure, return a dict with error info.
    """
    from google.protobuf import json_format
    try:
        instance = message_type()
        instance.ParseFromString(encoded_data)
        return json.loads(json_format.MessageToJson(instance))
    except Exception as e:
        return {"__parse_error__": str(e), "__raw_hex__": encoded_data[:256].hex(), "__raw_text_snippet__": None}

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
        resp = client.post(url, data=payload, headers=headers, timeout=15.0)
        try:
            data = resp.json()
        except Exception:
            # fallback to text
            data = {"__non_json_response__": resp.text[:512]}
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
        try:
            resp = client.post(url, data=payload_enc, headers=headers, timeout=15.0)
        except Exception as e:
            # Network failure
            return {"error": "network_error", "detail": str(e)}

        # Debug info: status and content-type
        content_type = resp.headers.get("content-type", "")
        status = resp.status_code
        raw = resp.content

        # If response is likely JSON or text, try to parse and return helpful message
        if b'{' in raw[:8] or b'<' in raw[:8] or 'application/json' in content_type:
            # server returning JSON or HTML error page
            text_snippet = resp.text[:1024]
            return {"error": "non_protobuf_response", "status": status, "content_type": content_type, "text_snippet": text_snippet}

        # Try parse protobuf safely
        parsed = decode_protobuf_safe(raw, FreeFire_pb2.LoginRes)
        if parsed is None or "__parse_error__" in parsed:
            return {"error": "protobuf_parse_failed", "status": status, "content_type": content_type, "parse_detail": parsed}

        # Normal expected case: parsed is dict with login result
        return {
            "accountId": parsed.get("accountId", ""),
            "token": parsed.get("token", ""),
            "ttl": parsed.get("ttl", 0),
            "serverUrl": parsed.get("serverUrl", ""),
            "raw_debug": {
                "status": status,
                "content_type": content_type,
                "raw_hex_prefix": raw[:256].hex()
            }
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
        response = requests.post(url, data=edata, headers=headers, verify=False, timeout=10)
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
            resp = await client.post(url, data=edata, headers=headers, timeout=10.0)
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
            if isinstance(token_data, dict) and token_data.get("error"):
                raise Exception(f"Login flow failed: {token_data}")

            token = token_data.get("token") or token_data.get("access_token")
            server_url = token_data.get("serverUrl") or token_data.get("serverUrl") or token_data.get("serverUrl")

            if not token or not server_url:
                raise Exception(f\"Invalid token/server response: {token_data}\")

            encrypted_uid = enc(uid)
            if encrypted_uid is None:
                raise Exception("Encryption of UID failed.")

            # Lấy số like trước
            before = make_request(encrypted_uid, server_url, token)
            if before is None:
                raise Exception("Failed to fetch 'before' like info.")

            jsone = MessageToJson(before)
            data_before = json.loads(jsone)
            before_like = int(data_before.get('AccountInfo', {}).get('Likes', 0))

            # Gửi like
            like_url = server_url + "/LikeProfile"
            asyncio.run(send_multiple_requests(uid, server_url, token, like_url))

            # Lấy số like sau
            after = make_request(encrypted_uid, server_url, token)
            if after is None:
                raise Exception("Failed to fetch 'after' like info.")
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
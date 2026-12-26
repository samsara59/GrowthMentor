// Shared by the WeChat and Feishu builds. The key never enters the request.
const { hmac } = require("@noble/hashes/hmac");
const { sha256 } = require("@noble/hashes/sha2");
const { bytesToHex, hexToBytes } = require("@noble/hashes/utils");

function utf8(text) {
  const bytes = encodeURIComponent(text).replace(/%([0-9a-f]{2})/gi,
    (_, pair) => String.fromCharCode(parseInt(pair, 16)));
  return Uint8Array.from(bytes, ch => ch.charCodeAt(0));
}

function record(text) {
  // Only a deduplication ID. Authentication uses the desktop-issued key.
  const seed = JSON.stringify([Date.now(), Math.random(), text]);
  return {id: bytesToHex(sha256(utf8(seed))).slice(0, 32), text};
}

function packet({device, key}, items) {
  if (!/^[a-f0-9]{32}$/.test(device) || !/^[a-f0-9]{64}$/.test(key))
    throw Error("配对文件格式无效");
  const payload = JSON.stringify({schema:"gm.capture.v1", device, items});
  const signature = bytesToHex(hmac(sha256, hexToBytes(key), utf8(payload)));
  return {device, payload, signature};
}

module.exports = {packet, record};

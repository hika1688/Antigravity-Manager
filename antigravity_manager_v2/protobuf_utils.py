from __future__ import annotations


def encode_varint(value: int) -> bytes:
    buf = bytearray()
    while value >= 0x80:
        buf.append((value & 0x7F) | 0x80)
        value >>= 7
    buf.append(value)
    return bytes(buf)


def read_varint(data: bytes, offset: int) -> tuple[int, int]:
    result = 0
    shift = 0
    pos = offset

    while pos < len(data):
        byte = data[pos]
        result |= (byte & 0x7F) << shift
        pos += 1
        if byte & 0x80 == 0:
            return result, pos
        shift += 7

    raise ValueError("数据不完整")


def skip_field(data: bytes, offset: int, wire_type: int) -> int:
    if wire_type == 0:
        _, new_offset = read_varint(data, offset)
        return new_offset
    if wire_type == 1:
        return offset + 8
    if wire_type == 2:
        length, content_offset = read_varint(data, offset)
        return content_offset + length
    if wire_type == 5:
        return offset + 4
    raise ValueError(f"未知 wire_type: {wire_type}")


def remove_field(data: bytes, field_num: int) -> bytes:
    result = bytearray()
    offset = 0

    while offset < len(data):
        start_offset = offset
        tag, new_offset = read_varint(data, offset)
        wire_type = tag & 7
        current_field = tag >> 3
        if current_field == field_num:
            offset = skip_field(data, new_offset, wire_type)
        else:
            next_offset = skip_field(data, new_offset, wire_type)
            result.extend(data[start_offset:next_offset])
            offset = next_offset

    return bytes(result)


def create_oauth_field(access_token: str, refresh_token: str, expiry: int) -> bytes:
    tag1 = (1 << 3) | 2
    field1 = encode_varint(tag1) + encode_varint(len(access_token)) + access_token.encode()

    tag2 = (2 << 3) | 2
    token_type = "Bearer"
    field2 = encode_varint(tag2) + encode_varint(len(token_type)) + token_type.encode()

    tag3 = (3 << 3) | 2
    field3 = encode_varint(tag3) + encode_varint(len(refresh_token)) + refresh_token.encode()

    timestamp_tag = (1 << 3) | 0
    timestamp_msg = encode_varint(timestamp_tag) + encode_varint(expiry)

    tag4 = (4 << 3) | 2
    field4 = encode_varint(tag4) + encode_varint(len(timestamp_msg)) + timestamp_msg

    oauth_info = field1 + field2 + field3 + field4

    tag6 = (6 << 3) | 2
    return encode_varint(tag6) + encode_varint(len(oauth_info)) + oauth_info

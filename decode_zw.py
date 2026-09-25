import sys

def extract_zw_from_file(filename):
    print(f"Reading {filename}...")
    try:
        with open(filename, 'r', encoding='utf-8') as f:
            content = f.read()
    except Exception as e:
        print(f"Error reading file: {e}")
        return

    bits = []
    # \u200C = 0, \u200B = 1
    for char in content:
        if char == '\u200C':
            bits.append(0)
        elif char == '\u200B':
            bits.append(1)

    if not bits:
        print("No zero-width characters found.")
        return

    print(f"Extracted {len(bits)} hidden bits.")

    # Convert to bytes
    bytes_arr = bytearray()
    for i in range(0, len(bits) - 7, 8):
        byte = 0
        for bit in range(8):
            byte |= (bits[i + bit] << (7 - bit))
        bytes_arr.append(byte)

    # Try to parse our header: FILENAME|SIZE|
    header_end = bytes_arr.find(b'|', bytes_arr.find(b'|') + 1)
    
    if header_end != -1:
        header = bytes_arr[:header_end].decode('utf-8', errors='ignore')
        parts = header.split('|')
        if len(parts) == 2:
            filename, size_str = parts
            try:
                expected_size = int(size_str)
                print(f"Header parsed. Expecting {filename} ({expected_size} bytes).")
                payload = bytes_arr[header_end + 1 : header_end + 1 + expected_size]
                
                out_name = "EXTRACTED_" + filename
                with open(out_name, 'wb') as f:
                    f.write(payload)
                print(f"Successfully extracted to {out_name}!")
                return
            except ValueError:
                pass

    print("Header not found or incomplete. Writing raw dump...")
    with open("raw_zw_dump.bin", "wb") as f:
        f.write(bytes_arr)

if __name__ == '__main__':
    import os
    if len(sys.argv) < 2:
        default_sample = os.path.join("samples", "demo_zw_sample.txt")
        if os.path.exists(default_sample):
            print(f"No argument provided. Testing with default sample: {default_sample}\n")
            extract_zw_from_file(default_sample)
        else:
            print('Usage: python decode_zw.py <copied_text_file.txt>')
    else:
        extract_zw_from_file(sys.argv[1])


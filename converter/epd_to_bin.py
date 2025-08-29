"""
EPD to Polyglot .bin Converter

Usage:
    1. Place your .epd file in the ../books/ folder (relative to this script).
    2. Run this script:
        python epd_to_bin.py input_file.epd output_file.bin
    3. The .bin file will be saved in the ../books/ folder.

Requires: python-chess
"""
import os
import sys
import chess
import struct

def epd_to_bin(epd_path, bin_path):
    entries = []
    with open(epd_path, 'r') as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            # Only take the FEN part (before first ';')
            fen = line.split(';')[0].strip()
            try:
                board = chess.Board()
                if fen != 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1':
                    board.set_fen(fen)
                move = None
                # Try to find a best move in the EPD (look for 'bm' or 'pv' tag)
                for part in line.split(';')[1:]:
                    part = part.strip()
                    if part.startswith('bm '):
                        move_str = part[3:].strip().split()[0]
                        try:
                            move = board.parse_san(move_str)
                        except Exception:
                            move = None
                        break
                    elif part.startswith('pv '):
                        move_str = part[3:].strip().split()[0]
                        try:
                            move = board.parse_san(move_str)
                        except Exception:
                            move = None
                        break
                if move is None:
                    # If no move found, skip this entry
                    continue
                entries.append((board, move))
            except Exception as e:
                print(f"Skipping line due to error: {e}\n{line}")
                continue

    # Write to .bin in Polyglot format
    def polyglot_key(board):
        # Polyglot Zobrist hash for the board
        import chess.polyglot
        return chess.polyglot.zobrist_hash(board)

    def move_to_polyglot(move):
        # Polyglot move encoding
        from_square = move.from_square
        to_square = move.to_square
        prom = move.promotion if move.promotion else 0
        return (
            (from_square & 0x3f) |
            ((to_square & 0x3f) << 6) |
            ((prom & 0x7) << 12)
        )

    with open(bin_path, "wb") as f:
        for board, move in entries:
            key = polyglot_key(board)
            move16 = move_to_polyglot(move)
            weight = 1
            learn = 0
            # Write as per Polyglot book format: 8 bytes key, 2 bytes move, 2 bytes weight, 4 bytes learn
            f.write(struct.pack(">QHHI", key, move16, weight, learn))
    print(f"Converted {len(entries)} positions from {epd_path} to {bin_path}")

def main():
    if len(sys.argv) != 3:
        print("Usage: python epd_to_bin.py input_file.epd output_file.bin")
        sys.exit(1)
    epd_file = sys.argv[1]
    bin_file = sys.argv[2]
    # If not absolute, assume ../books/
    if not os.path.isabs(epd_file):
        epd_file = os.path.join(os.path.dirname(__file__), '..', 'books', epd_file)
    if not os.path.isabs(bin_file):
        bin_file = os.path.join(os.path.dirname(__file__), '..', 'books', bin_file)
    epd_to_bin(epd_file, bin_file)

if __name__ == "__main__":
    main() 
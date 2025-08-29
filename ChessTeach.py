# main_chess_learner.py

import chess
import chess.engine  # To interact with UCI engines like Stockfish
import chess.pgn     # For PGN related utilities
import chess.polyglot  # For opening book support
import time
import os            # To help with path construction
from tkinter import filedialog

import tkinter as tk
from tkinter import messagebox, simpledialog

# --- Configuration ---
# IMPORTANT: YOU MUST CHANGE THIS PATH to where you extracted Stockfish
STOCKFISH_PATH = "C:/stockfish-windows-x86-64-avx2/stockfish/stockfish-windows-x86-64-avx2.exe" 

# --- Opening Book Configuration ---
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
BOOKS_DIR = os.path.join(SCRIPT_DIR, "books")

# Automatically select a .bin file if present, else .epd, else warn
OPENING_BOOK_PATH = None
if os.path.exists(BOOKS_DIR):
    bin_files = [f for f in os.listdir(BOOKS_DIR) if f.lower().endswith('.bin')]
    epd_files = [f for f in os.listdir(BOOKS_DIR) if f.lower().endswith('.epd')]
    if bin_files:
        OPENING_BOOK_PATH = os.path.join(BOOKS_DIR, bin_files[0])
        print(f"Using Polyglot .bin opening book: {bin_files[0]}")
    elif epd_files:
        OPENING_BOOK_PATH = os.path.join(BOOKS_DIR, epd_files[0])
        print(f"Using EPD opening book: {epd_files[0]}")
    else:
        print("Warning: No .bin or .epd opening book found in books directory.")
else:
    print("Warning: books directory does not exist.")

# --- Strategy Data ---
# Efficient opening pattern matching using a prefix tree (trie) for fast lookup.
# This allows thousands of openings to be added with minimal runtime impact.

class OpeningTrieNode:
    def __init__(self):
        self.children = {}
        self.opening_name = None

class OpeningTrie:
    def __init__(self):
        self.root = OpeningTrieNode()

    def insert(self, moves, name):
        node = self.root
        for move in moves:
            if move not in node.children:
                node.children[move] = OpeningTrieNode()
            node = node.children[move]
        node.opening_name = name

    def match(self, moves):
        """
        Returns the deepest matching opening name for the given move sequence.
        """
        node = self.root
        last_name = None
        for move in moves:
            if move in node.children:
                node = node.children[move]
                if node.opening_name:
                    last_name = node.opening_name
            else:
                break
        return last_name

class OpeningBook:
    def __init__(self, book_path):
        self.book_path = book_path
        self.reader = None
        self.epd_entries = {}  # Dictionary to store EPD entries
        self._initialize_reader()

    def _initialize_reader(self):
        """Initialize the book reader based on file extension."""
        try:
            if not os.path.exists(self.book_path):
                print(f"Warning: Opening book not found at {self.book_path}")
                return

            file_ext = os.path.splitext(self.book_path)[1].lower()
            
            if file_ext == '.bin':
                self.reader = chess.polyglot.open_reader(self.book_path)
                print(f"Successfully loaded Polyglot opening book from: {self.book_path}")
            elif file_ext == '.epd':
                self._load_epd_book()
                print(f"Successfully loaded EPD opening book from: {self.book_path}")
            else:
                print(f"Warning: Unsupported opening book format: {file_ext}")
        except Exception as e:
            print(f"Error loading opening book: {e}")
            self.reader = None

    def _load_epd_book(self):
        """Load an EPD opening book file."""
        try:
            print(f"Attempting to load EPD file: {self.book_path}")
            with open(self.book_path, 'r') as f:
                entry_count = 0
                for line in f:
                    line = line.strip()
                    if not line or line.startswith('#'):
                        continue
                    
                    # Split the line into position and operations
                    parts = line.split(';')
                    if not parts:
                        continue
                    
                    position = parts[0].strip()
                    try:
                        board = chess.Board()
                        # Parse the position part
                        if position != 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1':
                            board.set_fen(position)
                        
                        # Store the position hash and any associated operations
                        hash_value = chess.polyglot.zobrist_hash(board)
                        self.epd_entries[hash_value] = {
                            'fen': position,
                            'operations': parts[1:] if len(parts) > 1 else []
                        }
                        entry_count += 1
                    except Exception as e:
                        print(f"Error parsing EPD line: {line}, Error: {e}")
                        continue
                print(f"Successfully loaded {entry_count} positions from EPD file")
        except Exception as e:
            print(f"Error reading EPD file: {e}")

    def get_opening_name(self, board):
        """Get the opening name from either Polyglot or EPD book."""
        try:
            # Get the hash of the current position
            hash_value = chess.polyglot.zobrist_hash(board)
            
            # Try Polyglot book first
            if self.reader:
                entries = list(self.reader.find_all(hash_value))
                if entries:
                    best_entry = max(entries, key=lambda entry: entry.weight)
                    return best_entry.name
            
            # Try EPD book
            if hash_value in self.epd_entries:
                entry = self.epd_entries[hash_value]
                # Look for 'op' or 'name' operation in the EPD entry
                for operation in entry['operations']:
                    if operation.startswith('op ') or operation.startswith('name '):
                        return operation.split(' ', 1)[1].strip()
                return "Position from EPD book"  # Default name if no specific name found
            
        except Exception as e:
            print(f"Error reading from opening book: {e}")
        
        return None

    def close(self):
        """Close the opening book reader."""
        if self.reader:
            self.reader.close()
            self.reader = None
        self.epd_entries.clear()

# Example: Add as many openings as you want here.
OPENING_PATTERNS_LIST = [
    (("e2e4", "e7e5"), "King's Pawn Game"),
    (("e2e4", "c7c5"), "Sicilian Defense"),
    (("d2d4", "d7d5"), "Queen's Pawn Game"),
    (("d2d4", "g8f6"), "Indian Defense"),
    (("e2e4", "e7e5", "g1f3", "b8c6"), "Italian Game / Ruy Lopez (requires more moves to differentiate)"),
    (("e2e4", "e7e5", "g1f3", "b8c6", "f1c4"), "Italian Game (Giuoco Piano)"),
    (("e2e4", "e7e5", "g1f3", "b8c6", "f1b5"), "Ruy Lopez (Spanish Opening)"),
    (("c2c4",), "English Opening"),
    (("g1f3",), "Réti Opening"),
    # Add thousands more here without performance penalty
]

OPENING_TRIE = OpeningTrie()
for moves, name in OPENING_PATTERNS_LIST:
    OPENING_TRIE.insert(moves, name)

# Usage:
# opening_name = OPENING_TRIE.match(list_of_uci_moves)

class TacticalAnalyzer:
    def __init__(self):
        self.piece_values = {
            chess.PAWN: 1,
            chess.KNIGHT: 3,
            chess.BISHOP: 3.1,
            chess.ROOK: 5,
            chess.QUEEN: 9,
            chess.KING: 100  # High value to prioritize king safety
        }

    def analyze_tactics(self, board, last_move=None):
        """Analyze the current position for tactical opportunities and threats."""
        analysis_points = []
        
        # Get the color to analyze (opponent of the last move)
        color_to_analyze = not board.turn if last_move else board.turn
        
        # 1. Check for discovered attacks
        discovered_attacks = self._find_discovered_attacks(board, color_to_analyze)
        if discovered_attacks:
            analysis_points.extend(discovered_attacks)
        
        # 2. Check for skewers
        skewers = self._find_skewers(board, color_to_analyze)
        if skewers:
            analysis_points.extend(skewers)
        
        # 3. Check for hanging pieces
        hanging_pieces = self._find_hanging_pieces(board, color_to_analyze)
        if hanging_pieces:
            analysis_points.extend(hanging_pieces)
        
        # 4. Check for threats and suggest defensive moves
        threats = self._analyze_threats(board, color_to_analyze)
        if threats:
            analysis_points.extend(threats)
        
        return analysis_points

    def _find_discovered_attacks(self, board, color):
        """Find discovered attacks and checks."""
        discovered = []
        
        # Get all pieces of the given color
        for piece_type in chess.PIECE_TYPES:
            for square in board.pieces(piece_type, color):
                # Check if moving this piece would reveal an attack
                for target_square in chess.SQUARES:
                    move = chess.Move(square, target_square)
                    if move in board.legal_moves:
                        # Make a copy of the board to test the move
                        test_board = board.copy()
                        test_board.push(move)
                        
                        # Check if any piece can now attack after the move
                        for attacker_square in chess.SQUARES:
                            attacker = test_board.piece_at(attacker_square)
                            if attacker and attacker.color == color and attacker_square != target_square:
                                for victim_square in chess.SQUARES:
                                    victim = test_board.piece_at(victim_square)
                                    if victim and victim.color != color:
                                        attack_move = chess.Move(attacker_square, victim_square)
                                        if attack_move in test_board.legal_moves:
                                            # Found a discovered attack
                                            piece_name = chess.piece_name(piece_type)
                                            victim_name = chess.piece_name(victim.piece_type)
                                            discovered.append(
                                                f"Tactical: {chess.COLOR_NAMES[color].capitalize()} can make a discovered attack by moving {piece_name} from {chess.square_name(square)} to {chess.square_name(target_square)}, revealing an attack on {chess.COLOR_NAMES[victim.color].capitalize()}'s {victim_name} on {chess.square_name(victim_square)}"
                                            )
        
        return discovered

    def _find_skewers(self, board, color):
        """Find skewer opportunities."""
        skewers = []
        
        # Check for skewers from each piece
        for piece_type in [chess.ROOK, chess.BISHOP, chess.QUEEN]:
            for square in board.pieces(piece_type, color):
                # Get all squares this piece can attack
                for target_square in chess.SQUARES:
                    move = chess.Move(square, target_square)
                    if move in board.legal_moves:
                        # Check if there's a piece behind the target
                        direction = self._get_direction(square, target_square)
                        if direction:
                            behind_square = self._get_square_in_direction(target_square, direction)
                            if behind_square is not None:
                                behind_piece = board.piece_at(behind_square)
                                if behind_piece and behind_piece.color != color:
                                    # Check if the piece behind is more valuable
                                    if self.piece_values[behind_piece.piece_type] > self.piece_values[board.piece_at(target_square).piece_type]:
                                        skewers.append(
                                            f"Tactical: {chess.COLOR_NAMES[color].capitalize()} can create a skewer by moving {chess.piece_name(piece_type)} from {chess.square_name(square)} to {chess.square_name(target_square)}, threatening {chess.COLOR_NAMES[behind_piece.color].capitalize()}'s {chess.piece_name(behind_piece.piece_type)} on {chess.square_name(behind_square)}"
                                        )
        
        return skewers

    def _find_hanging_pieces(self, board, color):
        """Find pieces that are undefended or underdefended."""
        hanging = []
        
        for piece_type in chess.PIECE_TYPES:
            for square in board.pieces(piece_type, color):
                piece = board.piece_at(square)
                if piece:
                    # Count defenders and attackers
                    defenders = self._count_defenders(board, square, color)
                    attackers = self._count_attackers(board, square, not color)
                    
                    if defenders == 0 and attackers > 0:
                        hanging.append(
                            f"Warning: {chess.COLOR_NAMES[color].capitalize()}'s {chess.piece_name(piece_type)} on {chess.square_name(square)} is hanging (undefended) and can be captured by {chess.COLOR_NAMES[not color].capitalize()}"
                        )
                    elif defenders < attackers:
                        hanging.append(
                            f"Warning: {chess.COLOR_NAMES[color].capitalize()}'s {chess.piece_name(piece_type)} on {chess.square_name(square)} is underdefended ({defenders} defenders vs {attackers} attackers)"
                        )
        
        return hanging

    def _analyze_threats(self, board, color):
        """Analyze threats and suggest defensive moves."""
        threats = []
        
        # Check for immediate threats to each piece
        for piece_type in chess.PIECE_TYPES:
            for square in board.pieces(piece_type, color):
                piece = board.piece_at(square)
                if piece:
                    # Find all pieces that can attack this square
                    attackers = []
                    for attacker_square in chess.SQUARES:
                        attacker = board.piece_at(attacker_square)
                        if attacker and attacker.color != color:
                            move = chess.Move(attacker_square, square)
                            if move in board.legal_moves:
                                attackers.append((attacker_square, attacker))
                    
                    if attackers:
                        # Find defensive moves
                        defensive_moves = []
                        for defender_square in chess.SQUARES:
                            defender = board.piece_at(defender_square)
                            if defender and defender.color == color:
                                for target_square in chess.SQUARES:
                                    move = chess.Move(defender_square, target_square)
                                    if move in board.legal_moves:
                                        # Test if this move defends the piece
                                        test_board = board.copy()
                                        test_board.push(move)
                                        if not any(chess.Move(attacker_square, square) in test_board.legal_moves 
                                                 for attacker_square, _ in attackers):
                                            defensive_moves.append(f"{chess.piece_name(defender.piece_type)} to {chess.square_name(target_square)}")
                        
                        if defensive_moves:
                            threats.append(
                                f"Threat: {chess.COLOR_NAMES[color].capitalize()}'s {chess.piece_name(piece_type)} on {chess.square_name(square)} is under attack. Defensive options: {', '.join(defensive_moves)}"
                            )
        
        return threats

    def _count_defenders(self, board, square, color):
        """Count the number of pieces defending a square."""
        count = 0
        for defender_square in chess.SQUARES:
            defender = board.piece_at(defender_square)
            if defender and defender.color == color:
                move = chess.Move(defender_square, square)
                if move in board.legal_moves:
                    count += 1
        return count

    def _count_attackers(self, board, square, color):
        """Count the number of pieces attacking a square."""
        count = 0
        for attacker_square in chess.SQUARES:
            attacker = board.piece_at(attacker_square)
            if attacker and attacker.color == color:
                move = chess.Move(attacker_square, square)
                if move in board.legal_moves:
                    count += 1
        return count

    def _get_direction(self, from_square, to_square):
        """Get the direction vector between two squares."""
        from_file, from_rank = chess.square_file(from_square), chess.square_rank(from_square)
        to_file, to_rank = chess.square_file(to_square), chess.square_rank(to_square)
        
        if from_file == to_file:
            return (0, 1 if to_rank > from_rank else -1)
        elif from_rank == to_rank:
            return (1 if to_file > from_file else -1, 0)
        elif abs(to_file - from_file) == abs(to_rank - from_rank):
            return (1 if to_file > from_file else -1, 1 if to_rank > from_rank else -1)
        return None

    def _get_square_in_direction(self, square, direction):
        """Get the next square in a given direction."""
        file, rank = chess.square_file(square), chess.square_rank(square)
        new_file, new_rank = file + direction[0], rank + direction[1]
        
        if 0 <= new_file <= 7 and 0 <= new_rank <= 7:
            return chess.square(new_file, new_rank)
        return None

# --- Helper Functions ---
def get_stockfish_path():
    """Tries to find Stockfish, otherwise prompts the user via console."""
    global STOCKFISH_PATH 
    
    # First, check the globally defined STOCKFISH_PATH
    if os.path.exists(STOCKFISH_PATH) and os.access(STOCKFISH_PATH, os.X_OK):
        print(f"Using configured Stockfish path: {STOCKFISH_PATH}")
        return STOCKFISH_PATH

    print(f"\n--- Stockfish Not Found at Configured Path ---")
    print(f"Configured path: '{STOCKFISH_PATH}' is invalid or Stockfish is not executable.")
    
    # Attempt to find it if the path was just 'stockfish' (generic)
    if STOCKFISH_PATH.lower() == "stockfish" or not os.path.isabs(STOCKFISH_PATH):
        common_names = ["stockfish.exe", "stockfish", 
                        "stockfish-windows-x86-64-avx2.exe", 
                        "stockfish-windows-x86-64.exe", 
                        "stockfish_16_x64_avx2", "stockfish_15_x64_avx2"]
        
        # Check current directory
        for name in common_names:
            if os.path.exists(name) and os.access(name, os.X_OK):
                STOCKFISH_PATH = os.path.abspath(name)
                print(f"Found Stockfish in current directory: {STOCKFISH_PATH}")
                return STOCKFISH_PATH

        # Check common system paths (simplified)
        paths_to_check = []
        if os.name == 'nt': # Windows
            paths_to_check.extend([os.path.join(os.getenv("ProgramFiles", "C:\\Program Files"), "Stockfish", name) for name in common_names])
            paths_to_check.extend([os.path.join(os.getenv("ProgramFiles(x86)", "C:\\Program Files (x86)"), "Stockfish", name) for name in common_names])
            paths_to_check.extend([os.path.join("C:\\Stockfish", name) for name in common_names]) 
        else: # Linux/macOS
            paths_to_check.extend([os.path.join("/usr/local/bin", name) for name in common_names])
            paths_to_check.extend([os.path.join("/usr/bin", name) for name in common_names])
            paths_to_check.extend([os.path.join(os.path.expanduser("~"), "bin", name) for name in common_names])
        
        for path_attempt in paths_to_check:
            if os.path.exists(path_attempt) and os.access(path_attempt, os.X_OK):
                STOCKFISH_PATH = path_attempt
                print(f"Found Stockfish at: {STOCKFISH_PATH}")
                return STOCKFISH_PATH
    
    print("\n--- Manual Stockfish Configuration Required ---")
    print("Please provide the full path to your Stockfish executable.")
    print("Example (Windows): C:\\Stockfish\\stockfish_engine.exe")
    print("Example (Linux/macOS): /usr/local/bin/stockfish")
    
    while True:
        new_path = input("Enter Stockfish path: ").strip().replace("\"", "") 
        if os.path.exists(new_path) and os.access(new_path, os.X_OK):
            STOCKFISH_PATH = new_path
            print(f"Stockfish path set to: {STOCKFISH_PATH}")
            return STOCKFISH_PATH
        else:
            print(f"Path '{new_path}' is invalid or Stockfish not executable. Please try again.")

def setup_opening_book():
    """Helps users set up the opening book."""
    global OPENING_BOOK_PATH
    
    # Create books directory if it doesn't exist
    books_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "books")
    if not os.path.exists(books_dir):
        os.makedirs(books_dir)
    
    # Check if book already exists
    if os.path.exists(OPENING_BOOK_PATH):
        print(f"Opening book found at: {OPENING_BOOK_PATH}")
        return True
    
    print("\n--- Opening Book Not Found ---")
    print("The opening book is required for comprehensive opening recognition.")
    print("You can download a Polyglot opening book from:")
    print("1. https://github.com/official-stockfish/books")
    print("2. https://www.chessprogramming.org/Opening_Book")
    print("\nAfter downloading, place the .bin file in the 'books' directory.")
    
    while True:
        choice = input("\nWould you like to continue without the opening book? (y/n): ").lower()
        if choice == 'y':
            print("Continuing without opening book. Basic pattern recognition will be used.")
            return False
        elif choice == 'n':
            print("Please download an opening book and place it in the 'books' directory.")
            print("Then restart the program.")
            return False
        else:
            print("Please enter 'y' or 'n'.")

# --- Strategy Analysis Module ---
class StrategyAnalyzer:
    def __init__(self):
        self.identified_opening = None
        self.opening_moves_max_check = 10
        self.opening_book = OpeningBook(OPENING_BOOK_PATH)
        self.tactical_analyzer = TacticalAnalyzer()

    def __del__(self):
        """Cleanup opening book when analyzer is destroyed."""
        if hasattr(self, 'opening_book'):
            self.opening_book.close()

    def get_game_phase(self, board):
        num_moves = len(board.move_stack)
        
        if not self.identified_opening and num_moves < self.opening_moves_max_check * 2 : 
            non_pawn_king_pieces = 0
            for piece_type in [chess.QUEEN, chess.ROOK, chess.BISHOP, chess.KNIGHT]:
                non_pawn_king_pieces += len(board.pieces(piece_type, chess.WHITE))
                non_pawn_king_pieces += len(board.pieces(piece_type, chess.BLACK))
            if non_pawn_king_pieces > 10 and num_moves < 20 : 
                return "Opening"
        
        material_value = 0
        for sq in chess.SQUARES:
            piece = board.piece_at(sq)
            if piece:
                if piece.piece_type == chess.PAWN: material_value += 1
                elif piece.piece_type == chess.KNIGHT: material_value += 3
                elif piece.piece_type == chess.BISHOP: material_value += 3.1 
                elif piece.piece_type == chess.ROOK: material_value += 5
                elif piece.piece_type == chess.QUEEN: material_value += 9
        
        if num_moves < 15 and material_value > 65: 
            return "Opening"
        elif material_value > 35: 
            return "Mid-game"
        else: 
            return "Endgame"

    def analyze_position_and_move(self, board, last_move):
        analysis_points = []
        if not last_move: 
            return analysis_points

        # Determine color of the player who made the last_move
        moved_color_obj = board.piece_at(last_move.to_square).color
        moved_color_name = chess.COLOR_NAMES[moved_color_obj].capitalize()
        
        # 1. Opening Recognition using Polyglot book
        if not self.identified_opening and len(board.move_stack) <= self.opening_moves_max_check:
            # Try to get opening name from Polyglot book
            opening_name = self.opening_book.get_opening_name(board)
            
            if opening_name:
                self.identified_opening = opening_name
                analysis_points.append(f"Opening Identified: {opening_name}")
            else:
                # Fallback to basic pattern recognition if no book entry found
                current_moves_uci = tuple(move.uci() for move in board.move_stack)
                best_match_name = None
                best_match_len = 0
                for uci_seq, name in OPENING_PATTERNS_LIST:
                    if len(current_moves_uci) >= len(uci_seq):
                        if current_moves_uci[:len(uci_seq)] == uci_seq: 
                            if len(uci_seq) > best_match_len:
                                best_match_name = name
                                best_match_len = len(uci_seq)
                
                if best_match_name:
                    analysis_points.append(f"Opening Pattern: {best_match_name}")
                    self.identified_opening = best_match_name
                    if len(current_moves_uci) == best_match_len:
                         analysis_points.append(f"This is a main line of the {best_match_name}.")
                    else:
                         analysis_points.append(f"This is a variation within the {best_match_name}.")

        # 2. Game Phase and General Advice
        phase = self.get_game_phase(board)
        analysis_points.append(f"Current Phase: {phase}")

        if phase == "Opening":
            analysis_points.append("Tip: Control center, develop pieces, castle early.")
            moved_piece_obj = board.piece_at(last_move.to_square)
            if moved_piece_obj and moved_piece_obj.piece_type in [chess.KNIGHT, chess.BISHOP] and \
               chess.square_rank(last_move.from_square) in (0, 7): 
                analysis_points.append(f"Good: {moved_color_name} developing {chess.piece_name(moved_piece_obj.piece_type)}.")
            if board.is_castling(last_move):
                analysis_points.append(f"Good: {moved_color_name} castling for king safety.")

        elif phase == "Mid-game":
            analysis_points.append("Tip: Look for tactics, improve piece coordination, pawn structures.")
            if board.is_check(): # Check is against the current board.turn player
                 analysis_points.append(f"Tactical Alert: {moved_color_name} delivered CHECK!")

        elif phase == "Endgame":
            analysis_points.append("Tip: Activate king, push passed pawns, know basic mates.")
            for color in [chess.WHITE, chess.BLACK]:
                for pawn_sq in board.pieces(chess.PAWN, color):
                    if self.is_passed_pawn(board, pawn_sq, color):
                        analysis_points.append(f"Strategic: {chess.COLOR_NAMES[color].capitalize()} has passed pawn on {chess.square_name(pawn_sq)}.")
                        break 
                else: continue
                break

        # 3. Advanced Tactical Analysis
        tactical_points = self.tactical_analyzer.analyze_tactics(board, last_move)
        if tactical_points:
            analysis_points.extend(tactical_points)
        
        return analysis_points

    def is_passed_pawn(self, board, pawn_square, color):
        """Check if a pawn is passed (no enemy pawns in front or on adjacent files)."""
        pawn_file = chess.square_file(pawn_square)
        pawn_rank = chess.square_rank(pawn_square)
        
        # Check files adjacent to and including the pawn's file
        for file in range(max(0, pawn_file - 1), min(7, pawn_file + 1) + 1):
            # Check ranks in front of the pawn
            for rank in range(pawn_rank + 1, 8) if color == chess.WHITE else range(pawn_rank - 1, -1, -1):
                square = chess.square(file, rank)
                piece = board.piece_at(square)
                if piece and piece.piece_type == chess.PAWN and piece.color != color:
                    return False
        return True

# --- Tkinter Chess Board GUI ---
class ChessBoardGUI(tk.Frame):
    SQUARE_SIZE = 80  # Increased from 60 to make the board fill more area
    PIECE_UNICODES = {
        'P': '\u2659', 'N': '\u2658', 'B': '\u2657', 'R': '\u2656', 'Q': '\u2655', 'K': '\u2654',
        'p': '\u265F', 'n': '\u265E', 'b': '\u265D', 'r': '\u265C', 'q': '\u265B', 'k': '\u265A'
    }
    LIGHT_COLOR = "#F0D9B5" 
    DARK_COLOR = "#B58863"  
    SELECTED_COLOR = "#F7EC6E" 
    LAST_MOVE_FROM_COLOR = "#CDD26A" 
    LAST_MOVE_TO_COLOR = "#AAA23B"  
    BEST_MOVE_COLOR = "#ADD8E6"  # Light blue for best move suggestion

    def __init__(self, master, board_ref, on_move_callback):
        super().__init__(master)
        self.board_ref = board_ref 
        self.on_move_callback = on_move_callback
        self.selected_square_idx = None 
        self.last_move_uci = None 
        self.best_move_from = None
        self.best_move_to = None
        self.engine = None
        self.stockfish_path = None

        # Layout: left = board+info, right = move history
        self.main_frame = tk.Frame(self)
        self.main_frame.pack(side="left", fill="both", expand=True)
        self.right_frame = tk.Frame(self)
        self.right_frame.pack(side="right", fill="y", padx=10, pady=10)

        self.canvas = tk.Canvas(self.main_frame, width=8*self.SQUARE_SIZE, height=8*self.SQUARE_SIZE, borderwidth=0, highlightthickness=0)
        self.canvas.pack(side="top", fill="both", expand=True)
        self.canvas.bind("<Button-1>", self.on_click)
        
        self.info_label = tk.Label(self.main_frame, text="Turn: White", justify="left", anchor="w", font=("Arial", 12))
        self.info_label.pack(fill="x", padx=5, pady=2)
        
        self.analysis_text_widget = tk.Text(self.main_frame, height=5, wrap="word", font=("Arial", 10), relief="sunken", borderwidth=1)
        self.analysis_text_widget.pack(fill="x", padx=5, pady=5)
        self.analysis_text_widget.config(state=tk.DISABLED)

        # Add best move suggestion button (hidden by default)
        self.suggestion_button = tk.Button(self.main_frame, text="Show Best Move", command=self._show_best_move)
        self.suggestion_button.pack(pady=5)
        self.suggestion_button.pack_forget()  # Hide by default

        # Move history panel with grid layout
        self.move_history_label = tk.Label(self.right_frame, text="Move History", font=("Arial", 12, "bold"))
        self.move_history_label.grid(row=0, column=0, columnspan=3, sticky="ew")
        self.white_header = tk.Label(self.right_frame, text="White", font=("Arial", 11, "bold"), anchor="center", width=12)
        self.white_header.grid(row=1, column=1, sticky="ew")
        self.black_header = tk.Label(self.right_frame, text="Black", font=("Arial", 11, "bold"), anchor="center", width=12)
        self.black_header.grid(row=1, column=2, sticky="ew")
        self.move_history_frame = tk.Frame(self.right_frame)
        self.move_history_frame.grid(row=2, column=0, columnspan=3, sticky="nsew")
        self.right_frame.grid_rowconfigure(2, weight=1)
        self.right_frame.grid_columnconfigure(1, weight=1)
        self.right_frame.grid_columnconfigure(2, weight=1)
        self.move_history_rows = []
        self.update_move_history([], self.board_ref)

        self.draw_board()

    def set_engine(self, engine, stockfish_path):
        """Set the Stockfish engine reference."""
        self.engine = engine
        self.stockfish_path = stockfish_path

    def _show_best_move(self):
        """Show the best move suggestion from Stockfish."""
        if not self.engine or self.board_ref.is_game_over():
            return

        # Clear previous best move highlights
        self.best_move_from = None
        self.best_move_to = None
        self.draw_board()

        # Get best move from Stockfish
        try:
            result = self.engine.play(self.board_ref, chess.engine.Limit(time=0.5))
            if result.move:
                self.best_move_from = result.move.from_square
                self.best_move_to = result.move.to_square
                self.draw_board()
                
                # Add analysis text
                from_piece = self.board_ref.piece_at(self.best_move_from)
                to_square_name = chess.square_name(self.best_move_to)
                analysis_text = f"Best move: {chess.piece_name(from_piece.piece_type)} to {to_square_name}"
                self.set_analysis_text([analysis_text])
        except Exception as e:
            print(f"Error getting best move: {e}")

    def _get_square_coords(self, square_idx):
        file = chess.square_file(square_idx)
        rank = chess.square_rank(square_idx)
        gui_rank = 7 - rank 
        x1 = file * self.SQUARE_SIZE
        y1 = gui_rank * self.SQUARE_SIZE
        return x1, y1

    def draw_board(self):
        self.canvas.delete("all")
        for rank_idx in range(8): 
            for file_idx in range(8): 
                square_idx = chess.square(file_idx, rank_idx)
                x1, y1 = self._get_square_coords(square_idx)
                x2 = x1 + self.SQUARE_SIZE
                y2 = y1 + self.SQUARE_SIZE
                color = self.LIGHT_COLOR if (file_idx + rank_idx) % 2 != 0 else self.DARK_COLOR
                # Remove yellow background fill
                self.canvas.create_rectangle(x1, y1, x2, y2, fill=color, outline="")
                # Highlight best move squares if they exist
                if square_idx == self.best_move_from or square_idx == self.best_move_to:
                    color = self.BEST_MOVE_COLOR
                elif self.last_move_uci:
                    try:
                        move = chess.Move.from_uci(self.last_move_uci)
                        if square_idx == move.from_square:
                            color = self.LAST_MOVE_FROM_COLOR
                        elif square_idx == move.to_square:
                            color = self.LAST_MOVE_TO_COLOR
                    except ValueError:
                        self.last_move_uci = None
                if self.selected_square_idx == square_idx:
                    color = self.SELECTED_COLOR
                self.canvas.create_rectangle(x1, y1, x2, y2, fill=color, outline="")
                piece = self.board_ref.piece_at(square_idx)
                if piece:
                    piece_unicode = self.PIECE_UNICODES[piece.symbol()]
                    text_color = "black" if piece.color == chess.BLACK else "grey20" 
                    self.canvas.create_text(x1 + self.SQUARE_SIZE // 2, 
                                           y1 + self.SQUARE_SIZE // 2,
                                           text=piece_unicode, 
                                           font=("Arial", self.SQUARE_SIZE // 2 + 4, "bold"), 
                                           fill=text_color)
        turn_color_name = chess.COLOR_NAMES[self.board_ref.turn].capitalize()
        check_status = " (CHECK!)" if self.board_ref.is_check() else ""
        self.info_label.config(text=f"Turn: {turn_color_name}{check_status}")

    def set_analysis_text(self, analysis_lines):
        self.analysis_text_widget.config(state=tk.NORMAL)
        self.analysis_text_widget.delete(1.0, tk.END)
        if analysis_lines:
            self.analysis_text_widget.insert(tk.END, "\n".join(analysis_lines))
        else:
            self.analysis_text_widget.insert(tk.END, "No specific analysis for this move.")
        self.analysis_text_widget.config(state=tk.DISABLED)

    def on_click(self, event):
        if self.board_ref.is_game_over() or self.board_ref.turn != self.on_move_callback.__self__.player_color:
            return 

        file = event.x // self.SQUARE_SIZE
        gui_rank = event.y // self.SQUARE_SIZE
        rank = 7 - gui_rank 
        
        clicked_square_idx = chess.square(file, rank)

        if self.selected_square_idx is None:
            piece = self.board_ref.piece_at(clicked_square_idx)
            if piece and piece.color == self.board_ref.turn:
                self.selected_square_idx = clicked_square_idx
        else:
            is_pawn = self.board_ref.piece_at(self.selected_square_idx) and \
                      self.board_ref.piece_at(self.selected_square_idx).piece_type == chess.PAWN
            
            moving_piece_color = self.board_ref.piece_at(self.selected_square_idx).color
            promotion_target_rank = 7 if moving_piece_color == chess.WHITE else 0
            is_promotion_move = is_pawn and chess.square_rank(clicked_square_idx) == promotion_target_rank

            potential_move = None
            if is_promotion_move:
                promo_piece_char = simpledialog.askstring("Pawn Promotion", "Promote to (q, r, b, n)?", parent=self.master)
                if promo_piece_char and promo_piece_char.lower() in ['q', 'r', 'b', 'n']:
                    promo_map = {'q': chess.QUEEN, 'r': chess.ROOK, 'b': chess.BISHOP, 'n': chess.KNIGHT}
                    potential_move = chess.Move(self.selected_square_idx, clicked_square_idx, promotion=promo_map[promo_piece_char.lower()])
                else: 
                    self.selected_square_idx = None 
                    self.draw_board()
                    return
            else:
                potential_move = chess.Move(self.selected_square_idx, clicked_square_idx)

            if potential_move and potential_move in self.board_ref.legal_moves:
                # Check if this move matches the best move suggestion
                if self.best_move_from is not None and self.best_move_to is not None:
                    best_move = chess.Move(self.best_move_from, self.best_move_to)
                    if potential_move != best_move:
                        # Get the best move details for the message
                        from_piece = self.board_ref.piece_at(self.best_move_from)
                        to_square_name = chess.square_name(self.best_move_to)
                        message = f"That wasn't the best move. The best move was {chess.piece_name(from_piece.piece_type)} to {to_square_name}"
                        self.set_analysis_text([message])
                
                self.on_move_callback(potential_move) 
                self.selected_square_idx = None 
                # Clear best move highlights after move is made
                self.best_move_from = None
                self.best_move_to = None
            elif self.board_ref.piece_at(clicked_square_idx) and \
                 self.board_ref.piece_at(clicked_square_idx).color == self.board_ref.turn:
                self.selected_square_idx = clicked_square_idx
            else:
                self.selected_square_idx = None 
        
        self.draw_board()

    def set_last_move_highlight(self, move_uci):
        """Set the last move highlight on the board."""
        self.last_move_uci = move_uci
        self.draw_board()

    def show_best_move_button(self, show=True):
        if show:
            self.suggestion_button.pack(pady=5)
        else:
            self.suggestion_button.pack_forget()

    def update_move_history(self, move_history, board):
        # Clear previous rows
        for widget in self.move_history_frame.winfo_children():
            widget.destroy()
        moves = []
        temp_board = chess.Board()
        for idx, move in enumerate(move_history):
            san = temp_board.san(move)
            piece = temp_board.piece_at(move.from_square)
            icon = self.PIECE_UNICODES[piece.symbol()] if piece else ""
            is_capture = "x" in san
            moves.append((icon, san, is_capture))
            temp_board.push(move)
        # Place moves in columns
        for i in range(0, len(moves), 2):
            move_num = i//2 + 1
            white_icon, white_move, white_cap = moves[i]
            if i+1 < len(moves):
                black_icon, black_move, black_cap = moves[i+1]
            else:
                black_icon, black_move, black_cap = "", "", False
            move_num_label = tk.Label(self.move_history_frame, text=f"{move_num}.", font=("Consolas", 12), anchor="e", width=4)
            move_num_label.grid(row=move_num, column=0, sticky="e", padx=(2,2))
            white_label = tk.Label(self.move_history_frame, text=f"{white_icon}{white_move}", font=("Consolas", 12, "bold") if white_cap else ("Consolas", 12), fg="#C70039" if white_cap else "black", anchor="w", width=14)
            white_label.grid(row=move_num, column=1, sticky="w", padx=(2,2))
            black_label = tk.Label(self.move_history_frame, text=f"{black_icon}{black_move}", font=("Consolas", 12, "bold") if black_cap else ("Consolas", 12), fg="#C70039" if black_cap else "black", anchor="w", width=14)
            black_label.grid(row=move_num, column=2, sticky="w", padx=(2,2))

# --- Main Game Class ---
class ChessAILearningGame:
    def __init__(self, stockfish_path_val):
        self.board = chess.Board()
        self.analyzer = StrategyAnalyzer()
        self.engine = None
        self.stockfish_path = stockfish_path_val
        self._original_cwd = os.getcwd() 

        try:
            engine_dir = os.path.dirname(self.stockfish_path)
            if engine_dir and os.path.exists(engine_dir) and os.path.isdir(engine_dir): # Ensure it's a directory
                 os.chdir(engine_dir) 
            self.engine = chess.engine.SimpleEngine.popen_uci(self.stockfish_path)
            print(f"Stockfish engine initialized successfully from: {self.stockfish_path}")
        except chess.engine.EngineTerminatedError as e:
            print(f"ERROR: Stockfish engine terminated unexpectedly. Path: {self.stockfish_path}. Error: {e}")
        except FileNotFoundError:
            print(f"ERROR: Stockfish engine not found at '{self.stockfish_path}'. Check path and permissions.")
        except PermissionError:
            print(f"ERROR: Permission denied for Stockfish at '{self.stockfish_path}'. Make sure it's executable.")
        except Exception as e:
            print(f"An unexpected error occurred while initializing Stockfish: {e}")
        finally:
            os.chdir(self._original_cwd) 

        if not self.engine:
            print("WARNING: Game will proceed without AI opponent due to engine initialization failure.")

        self.player_color = None
        self.ai_color = None
        self.root = None
        self.gui = None
        self.analysis_info = [] # Stores list of analysis strings
        self.last_move_obj = None # Stores the last chess.Move object made
        self.move_history = []  # Store move history
        self.game_pgn = chess.pgn.Game()  # Create a PGN game object

        # Difficulty: 1 (easy), 2 (medium), 3 (hard)
        self.difficulty_level = 2

    def _setup_player_color_choice(self): # Renamed for clarity
        """Gets player's color choice using a simple dialog."""
        color_choice_win = tk.Toplevel(self.root)
        color_choice_win.title("Choose Your Color")
        color_choice_win.transient(self.root) 
        color_choice_win.grab_set() 

        tk.Label(color_choice_win, text="Which color do you want to play as?", pady=10).pack()
        btn_frame = tk.Frame(color_choice_win)
        btn_frame.pack(pady=10)

        def set_color_and_close(color_val):
            self.player_color = color_val
            self.ai_color = not color_val 
            color_name = "White" if self.player_color == chess.WHITE else "Black"
            ai_color_name = "Black" if self.player_color == chess.WHITE else "White"
            print(f"Player is {color_name}, AI is {ai_color_name}.")
            color_choice_win.destroy()

        tk.Button(btn_frame, text="White", width=10, command=lambda: set_color_and_close(chess.WHITE)).pack(side="left", padx=20)
        tk.Button(btn_frame, text="Black", width=10, command=lambda: set_color_and_close(chess.BLACK)).pack(side="right", padx=20)
        
        self.root.update_idletasks() 
        x = self.root.winfo_x() + (self.root.winfo_width() // 2) - (color_choice_win.winfo_reqwidth() // 2)
        y = self.root.winfo_y() + (self.root.winfo_height() // 2) - (color_choice_win.winfo_reqheight() // 2)
        color_choice_win.geometry(f"+{x}+{y}")
        
        self.root.wait_window(color_choice_win) 

    def _handle_player_move(self, move_obj): # Formerly _get_player_move
        """Called by GUI when player makes a move."""
        if self.board.is_game_over() or self.board.turn != self.player_color:
            return 

        self.board.push(move_obj)
        self.last_move_obj = move_obj 
        self.analysis_info = self.analyzer.analyze_position_and_move(self.board, move_obj)
        
        self.gui.set_last_move_highlight(move_obj.uci()) 
        self.gui.set_analysis_text(self.analysis_info)
        self.gui.draw_board() # Redraw board after player move
        self.gui.update_move_history(self.move_history + [move_obj], self.board)

        if self.board.is_game_over(claim_draw=True):
            self._end_game_sequence()
        else:
            self.root.after(100, self._process_ai_turn) # Schedule AI's turn

        self.move_history.append(move_obj)  # Add move to history

    def _get_ai_stockfish_move(self): # Formerly _get_ai_move
        """Gets a move from the Stockfish engine with error handling and GUI updates."""
        if not self.engine:
            messagebox.showerror("AI Error", "AI engine is not available. Cannot make AI move.", parent=self.root)
            return None
        
        print("AI is thinking...")
        self.gui.info_label.config(text=f"Turn: {chess.COLOR_NAMES[self.ai_color].capitalize()} (AI is thinking...)")
        self.root.update_idletasks() 

        # Difficulty: adjust think_time based on self.difficulty_level
        if self.difficulty_level == 1:
            think_time = 0.3 + min(self.board.fullmove_number * 0.03, 1.0)
        elif self.difficulty_level == 2:
            think_time = 0.7 + min(self.board.fullmove_number * 0.07, 2.0)
        else:  # hard
            think_time = 1.5 + min(self.board.fullmove_number * 0.12, 3.0)

        try:
            result = self.engine.play(self.board, chess.engine.Limit(time=think_time)) 
            print(f"AI plays: {self.board.san(result.move)} (UCI: {result.move.uci()})")
            return result.move
        except chess.engine.EngineError as e:
            messagebox.showerror("AI Engine Error", f"Stockfish engine error: {e}\nAI cannot make a move.", parent=self.root)
            print(f"Stockfish engine error: {e}")
            return None
        except Exception as e:
            messagebox.showerror("AI Error", f"Unexpected error during AI move: {e}", parent=self.root)
            print(f"Unexpected error during AI move: {e}")
            return None

    def _process_ai_turn(self): # Formerly _next_turn, now made more robust
        """Handles the AI's turn, including making the move and updating the game state."""
        if self.board.is_game_over(claim_draw=True) or self.board.turn == self.player_color:
            self.gui.draw_board() # Ensure final board state is shown if game ended
            return

        ai_move = self._get_ai_stockfish_move()
        
        if ai_move is None:
            self._end_game_sequence(message="AI unable to move. Game halted.") 
            return

        self.board.push(ai_move)
        self.last_move_obj = ai_move
        self.analysis_info = self.analyzer.analyze_position_and_move(self.board, ai_move)
        
        self.gui.set_last_move_highlight(ai_move.uci())
        self.gui.set_analysis_text(self.analysis_info)
        self.gui.draw_board() # Redraw board after AI move
        self.gui.update_move_history(self.move_history + [ai_move], self.board)

        if self.board.is_game_over(claim_draw=True):
            self._end_game_sequence()

        self.move_history.append(ai_move)  # Add move to history

    def _end_game_sequence(self, message=None): # Formerly _end_game, made more robust
        """Handles end of game: determines result, shows message."""
        self.gui.draw_board() # Ensure final board state is shown

        result_str = self.board.result(claim_draw=True)
        outcome_message = ""

        if message: 
            outcome_message = message
        elif self.board.is_checkmate():
            winner_color = not self.board.turn 
            winner_name = chess.COLOR_NAMES[winner_color].capitalize()
            outcome_message = f"Checkmate! {winner_name} wins. ({result_str})"
        elif self.board.is_stalemate():
            outcome_message = f"Stalemate! It's a draw. ({result_str})"
        elif self.board.is_insufficient_material():
            outcome_message = f"Draw due to insufficient material. ({result_str})"
        else: 
            outcome_message = f"Game Over. Result: {result_str}"
            if result_str == "1-0": outcome_message += " (White wins)"
            elif result_str == "0-1": outcome_message += " (Black wins)"

        print(f"Game Over: {outcome_message}")
        current_analysis_display = self.gui.analysis_text_widget.get(1.0, tk.END).strip()
        full_outcome_display = f"{outcome_message}\n\n--- Last Analysis ---\n{current_analysis_display}"
        self.gui.set_analysis_text([full_outcome_display]) # Display final outcome and last analysis

        messagebox.showinfo("Game Over", outcome_message, parent=self.root)

    def quit_application(self):
        """Properly closes the engine and the Tkinter application."""
        print("Quit application requested.")
        if self.engine:
            try:
                self.engine.quit()
                print("Stockfish engine closed.")
            except chess.engine.EngineError as e:
                print(f"Error quitting Stockfish engine: {e}")
            except Exception as e:
                print(f"Unexpected error quitting Stockfish: {e}")
        
        if self.root:
            self.root.destroy()
        
        if hasattr(self, '_original_cwd') and os.getcwd() != self._original_cwd :
             try:
                os.chdir(self._original_cwd)
                print(f"Restored CWD to: {self._original_cwd}")
             except Exception as e:
                print(f"Warning: Could not restore CWD: {e}")

    def _reset_game(self):
        """Resets the game to a new game, keeping the current difficulty."""
        print("Starting new game...")
        # Close engine and re-initialize
        if self.engine:
            try:
                self.engine.quit()
            except Exception:
                pass
        self.board = chess.Board()
        self.analyzer = StrategyAnalyzer()
        try:
            engine_dir = os.path.dirname(self.stockfish_path)
            if engine_dir and os.path.exists(engine_dir) and os.path.isdir(engine_dir):
                os.chdir(engine_dir)
            self.engine = chess.engine.SimpleEngine.popen_uci(self.stockfish_path)
        except Exception as e:
            print(f"Error re-initializing Stockfish: {e}")
        finally:
            os.chdir(self._original_cwd)
        self.analysis_info = []
        self.last_move_obj = None
        self.gui.board_ref = self.board
        self.gui.selected_square_idx = None
        self.gui.last_move_uci = None
        self.gui.set_analysis_text(["New game started!"])
        self.gui.draw_board()
        self._setup_player_color_choice()
        if self.player_color is None:
            self.quit_application()
            return
        if self.player_color == chess.BLACK:
            self.root.after(200, self._process_ai_turn)
        self.move_history = []  # Clear move history
        self.game_pgn = chess.pgn.Game()  # Reset PGN game

    def _set_difficulty(self, level):
        """Set the AI difficulty level."""
        self.difficulty_level = level
        level_name = {1: "Easy", 2: "Medium", 3: "Hard"}[level]
        print(f"Difficulty set to: {level_name}")
        self.gui.set_analysis_text([f"Difficulty set to: {level_name}"])
        self.gui.draw_board()

    def _show_difficulty_dialog(self):
        """Show a dialog to select difficulty level."""
        diff_win = tk.Toplevel(self.root)
        diff_win.title("Select Difficulty")
        diff_win.transient(self.root)
        diff_win.grab_set()
        tk.Label(diff_win, text="Select AI Difficulty Level:", pady=10).pack()
        btn_frame = tk.Frame(diff_win)
        btn_frame.pack(pady=10)
        def set_and_close(level):
            self._set_difficulty(level)
            diff_win.destroy()
        tk.Button(btn_frame, text="Easy", width=10, command=lambda: set_and_close(1)).pack(side="left", padx=10)
        tk.Button(btn_frame, text="Medium", width=10, command=lambda: set_and_close(2)).pack(side="left", padx=10)
        tk.Button(btn_frame, text="Hard", width=10, command=lambda: set_and_close(3)).pack(side="left", padx=10)
        self.root.update_idletasks()
        x = self.root.winfo_x() + (self.root.winfo_width() // 2) - (diff_win.winfo_reqwidth() // 2)
        y = self.root.winfo_y() + (self.root.winfo_height() // 2) - (diff_win.winfo_reqheight() // 2)
        diff_win.geometry(f"+{x}+{y}")
        self.root.wait_window(diff_win)

    def _save_game(self):
        """Save the game to a PGN file."""
        if not self.move_history:
            messagebox.showinfo("Save Game", "No moves to save!", parent=self.root)
            return

        # Create a PGN game
        game = chess.pgn.Game()
        game.headers["Event"] = "Chess Teacher Game"
        game.headers["Date"] = time.strftime("%Y.%m.%d")
        game.headers["White"] = "AI" if self.ai_color == chess.WHITE else "Player"
        game.headers["Black"] = "Player" if self.ai_color == chess.WHITE else "AI"
        game.headers["Result"] = self.board.result()

        # Add moves to the game
        node = game
        for move in self.move_history:
            node = node.add_variation(move)

        # Get save file path
        file_path = filedialog.asksaveasfilename(
            defaultextension=".pgn",
            filetypes=[("PGN files", "*.pgn"), ("All files", "*.*")],
            title="Save Game"
        )
        
        if file_path:
            try:
                with open(file_path, 'w') as f:
                    f.write(str(game))
                messagebox.showinfo("Save Game", "Game saved successfully!", parent=self.root)
            except Exception as e:
                messagebox.showerror("Save Error", f"Error saving game: {e}", parent=self.root)

    def play(self):
        """Main game loop using Tkinter GUI."""
        self.root = tk.Tk()
        self.root.title("Chess Learner AI")
        self.root.protocol("WM_DELETE_WINDOW", self.quit_application)

        # --- Add Menu Bar ---
        menubar = tk.Menu(self.root)
        filemenu = tk.Menu(menubar, tearoff=0)
        filemenu.add_command(label="New Game", command=self._reset_game)
        filemenu.add_command(label="Difficulty Level", command=self._show_difficulty_dialog)
        filemenu.add_command(label="Save Game", command=self._save_game)
        filemenu.add_separator()
        # Add Best Move menu option
        def toggle_best_move():
            if hasattr(self.gui, 'show_best_move_button'):
                self.gui.show_best_move_button(True)
        filemenu.add_command(label="Best Move", command=toggle_best_move)
        filemenu.add_separator()
        filemenu.add_command(label="Close", command=self.quit_application)
        menubar.add_cascade(label="File", menu=filemenu)
        self.root.config(menu=menubar)

        self._setup_player_color_choice() 

        if self.player_color is None: 
            print("No color chosen. Exiting.")
            self.quit_application()
            return

        self.gui = ChessBoardGUI(self.root, self.board, self._handle_player_move)
        if self.engine:
            self.gui.set_engine(self.engine, self.stockfish_path)
        self.gui.pack(fill="both", expand=True)
        
        initial_analysis = ["Welcome! Click a piece and then its destination."]
        if self.player_color == chess.WHITE:
            initial_analysis.append("You are White. Your turn.")
        else:
            initial_analysis.append("You are Black. AI (White) will move first.")
        self.gui.set_analysis_text(initial_analysis)
        self.gui.draw_board() 
        self.gui.show_best_move_button(False)  # Hide by default
        self.gui.update_move_history(self.move_history, self.board)

        if self.player_color == chess.BLACK:
            self.root.after(200, self._process_ai_turn)
        else:
            # If AI is white, show opening analysis after its first move
            if self.board.fullmove_number == 1 and self.board.turn == chess.BLACK and len(self.board.move_stack) == 1:
                analysis_info = self.analyzer.analyze_position_and_move(self.board, self.board.move_stack[-1])
                self.gui.set_analysis_text(analysis_info)
        
        self.root.mainloop()

# --- Main Execution ---
if __name__ == "__main__":
    main_script_original_cwd = os.getcwd()
    print(f"Script started in: {main_script_original_cwd}")
    print("Welcome to Chess Learner AI!")
    
    effective_stockfish_path = get_stockfish_path() # Modifies global STOCKFISH_PATH

    if not effective_stockfish_path or not os.path.exists(effective_stockfish_path):
        print("CRITICAL: Stockfish path not resolved or invalid.")
        temp_root = tk.Tk()
        temp_root.withdraw()
        messagebox.showerror("Stockfish Configuration Error",
                             f"Stockfish executable not found or configured correctly at:\n'{STOCKFISH_PATH}'\n\nThe AI opponent will not work. Please check the STOCKFISH_PATH variable in the script or provide the correct path if prompted on the console.",
                             parent=None) 
        temp_root.destroy()
    
    # Setup opening book
    setup_opening_book()
    
    game = ChessAILearningGame(stockfish_path_val=STOCKFISH_PATH) 
    game.play() 
    
    print("\nThanks for playing!")

    if os.getcwd() != main_script_original_cwd:
        try:
            os.chdir(main_script_original_cwd)
            print(f"Successfully restored CWD to: {main_script_original_cwd} after game.")
        except Exception as e:
            print(f"Warning: Could not restore CWD to {main_script_original_cwd} after game: {e}")
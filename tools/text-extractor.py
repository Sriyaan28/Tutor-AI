import pytesseract
import cv2
import numpy as np
import os
import fitz  # PyMuPDF for PDFs
from docx import Document
from PIL import Image
import io
import logging

# Configure Logging
logging.basicConfig(level=logging.INFO, format='%(levelname)s: %(message)s')
logger = logging.getLogger(__name__)

# --- CONFIGURATION ---
# If Tesseract is not in your PATH, uncomment and set this:
# pytesseract.pytesseract.tesseract_cmd = r'C:\Program Files\Tesseract-OCR\tesseract.exe'

class TextExtractor:
    def __init__(self, lang='eng'):
        self.lang = lang
        # --oem 3: Default engine
        # --psm 3: Auto page segmentation (Good for general text)
        self.tess_config = r'--oem 3 --psm 3'

    def extract(self, file_input, extension=None):
        """
        Main function. Accepts file path (str) OR file stream (from app.py).
        Automatically routes to the correct processor.
        """
        try:
            # --- 1. DETERMINE FILE TYPE ---
            filename = ""
            is_stream = False

            if isinstance(file_input, str):
                # Input is a File Path
                if not os.path.exists(file_input):
                    return "Error: File path not found."
                filename = file_input.lower()
            else:
                # Input is a Stream (from app.py)
                is_stream = True
                if extension:
                    filename = extension.lower()
                else:
                    return "Error: File extension missing for stream."

            # --- 2. ROUTE TO PROCESSOR ---
            
            # A. Word Documents (No OCR needed - Super Fast)
            if filename.endswith('.docx'):
                return self._process_docx(file_input)

            # B. PDFs (Convert to images -> OCR)
            elif filename.endswith('.pdf'):
                return self._process_pdf(file_input, is_stream)

            # C. Images (Pre-process -> OCR)
            else:
                # Load image properly based on input type
                if is_stream:
                    img = Image.open(file_input)
                    img = np.array(img)
                else:
                    img = cv2.imread(file_input)
                
                return self._process_image(img)

        except Exception as e:
            logger.error(f"Extraction Error: {e}")
            return f"Error processing file: {str(e)}"

    def _process_image(self, img_array):
        """
        Standard Image OCR Pipeline:
        1. Convert to Grayscale
        2. Binarize (Black & White)
        3. Tesseract Read
        """
        try:
            if img_array is None: return "Error: Image not loaded."

            # Convert RGB/RGBA to BGR if needed (OpenCV expects BGR)
            if len(img_array.shape) == 3:
                # Check for Alpha channel (RGBA)
                if img_array.shape[2] == 4:
                    img_array = cv2.cvtColor(img_array, cv2.COLOR_RGBA2BGR)
                else:
                    # Assuming RGB (PIL) -> BGR (OpenCV)
                    img_array = cv2.cvtColor(img_array, cv2.COLOR_RGB2BGR)

            # 1. Grayscale
            gray = cv2.cvtColor(img_array, cv2.COLOR_BGR2GRAY)

            # 2. Thresholding (Critical for accuracy)
            # Otsu's method determines the best value to separate text from background
            _, binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)

            # 3. Extract
            text = pytesseract.image_to_string(binary, config=self.tess_config, lang=self.lang)
            return text.strip()

        except Exception as e:
            return f"Image OCR Error: {e}"

    def _process_pdf(self, input_data, is_stream=False):
        """Converts PDF pages to images for OCR."""
        full_text = []
        try:
            # Open PDF
            if is_stream:
                doc = fitz.open(stream=input_data.read(), filetype="pdf")
            else:
                doc = fitz.open(input_data)

            for i, page in enumerate(doc):
                # Render page to high-res image (300 DPI)
                pix = page.get_pixmap(dpi=300)
                
                # Convert fitz Pixmap -> Numpy Array
                img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.h, pix.w, pix.n)
                
                # Handle Colorspace
                if pix.n == 3: # RGB
                    img = cv2.cvtColor(img, cv2.COLOR_RGB2BGR)
                elif pix.n == 4: # RGBA
                    img = cv2.cvtColor(img, cv2.COLOR_RGBA2BGR)

                # Send to OCR
                text = self._process_image(img)
                full_text.append(f"--- Page {i+1} ---\n{text}")

            return "\n".join(full_text)
        except Exception as e:
            return f"PDF Error: {e}"

    def _process_docx(self, input_data):
        """Reads text directly from Word docs."""
        try:
            doc = Document(input_data)
            return "\n".join([p.text for p in doc.paragraphs])
        except Exception as e:
            return f"DOCX Error: {e}"

# --- INDEPENDENT TESTING BLOCK ---
if __name__ == "__main__":
    extractor = TextExtractor()
    print("\n--- STANDARD PRO EXTRACTOR ---")
    
    # User Input
    user_path = input("Enter file path (Image, PDF, Docx): ").strip().replace('"', '')
    
    if os.path.exists(user_path):
        print(f"Processing: {user_path}...")
        result = extractor.extract(user_path)
        
        print("\n--- RESULT ---")
        print(result[:2000] + ("..." if len(result) > 2000 else "")) # Limit output for console
    else:
        print("❌ File not found. Check the path.")
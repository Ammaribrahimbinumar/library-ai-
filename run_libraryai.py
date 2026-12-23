from libraryai.config import host, port
import uvicorn

if __name__ == "__main__":
    uvicorn.run("libraryai.main:app", host=host(), port=port(), reload=False)

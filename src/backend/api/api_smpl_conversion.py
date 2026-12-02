from pathlib import Path
from fastapi import APIRouter, HTTPException, Response
from backend.smpl_conversion import ConversionOptions, ConversionStatus, SmplConversionService

router = APIRouter()
service = SmplConversionService(Path(__file__).resolve().parents[3])


@router.post('/start_smpl_conversion', response_model=ConversionStatus, status_code=202)
def start_smpl_conversion(options: ConversionOptions) -> ConversionStatus:
    try:
        return service.start(options)
    except (OSError, ValueError) as error:
        raise HTTPException(status_code=503, detail=str(error)) from error


@router.get('/status', response_model=ConversionStatus)
def get_smpl_conversion_status(response: Response) -> ConversionStatus:
    response.headers['Cache-Control'] = 'no-store'
    return service.snapshot()

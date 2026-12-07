"""Apply the narrow compatibility fixes needed by the legacy VPoser v1 stack.

Only the ignored external checkouts and the isolated fitting environment are changed.
Training/rendering extras are intentionally excluded from this inference-only setup.
"""

from pathlib import Path
import sysconfig


def replace_checked(path: Path, old: str, new: str) -> None:
    source = path.read_text(encoding='utf-8')
    if new in source:
        return
    if old not in source:
        raise ValueError(f'Unexpected dependency source; compatibility fix refused: {path}')
    path.write_text(source.replace(old, new), encoding='utf-8')


def main() -> None:
    root = Path(__file__).resolve().parents[3]
    tools = root / 'data' / 'smpl_tools'
    replace_checked(
        tools / 'configer' / 'setup.py',
        'from setuptools import setup, convert_path',
        'from setuptools import setup',
    )
    setup = tools / 'human_body_prior' / 'setup.py'
    source = setup.read_text(encoding='utf-8')
    marker = '# motion_viz: inference-only dependencies, compatible with modern CPU PyTorch.'
    if marker not in source:
        start = source.index('      install_requires=')
        end = source.index('      classifiers=', start)
        source = (
            source[:start]
            + f'      {marker}\n'
            + "      install_requires=['torch>=2', 'numpy', 'torchgeometry==0.1.2', 'configer>=1.4.1'],\n"
            + source[end:]
        )
        setup.write_text(source, encoding='utf-8')
    # Upstream's README documents these Boolean-mask fixes for modern PyTorch.
    conversions = Path(sysconfig.get_path('purelib')) / 'torchgeometry' / 'core' / 'conversions.py'
    if conversions.is_file():
        for old, new in (
            ('mask_c1 = mask_d2 * (1 - mask_d0_d1)', 'mask_c1 = mask_d2 * (~mask_d0_d1)'),
            ('mask_c2 = (1 - mask_d2) * mask_d0_nd1', 'mask_c2 = (~mask_d2) * mask_d0_nd1'),
            ('mask_c3 = (1 - mask_d2) * (1 - mask_d0_nd1)', 'mask_c3 = (~mask_d2) * (~mask_d0_nd1)'),
        ):
            replace_checked(conversions, old, new)


if __name__ == '__main__':
    main()

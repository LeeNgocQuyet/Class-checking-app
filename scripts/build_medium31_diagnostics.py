"""Isolated final PhoWhisper-medium comparison on the same 0-31s clip."""
import json
from pathlib import Path
from build_phowhisper_demo import cell
from build_phowhisper_diagnostics import build

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT/'notebooks'/'phowhisper-medium-reference31'


def main():
    nb, metadata = build()
    for index, current in enumerate(nb['cells']):
        source = current['source'].replace('vinai/PhoWhisper-base','vinai/PhoWhisper-medium')
        source = source.replace('PhoWhisper-base','PhoWhisper-medium')
        source = source.replace('7ebdb9e88f5cc5271fb88f4d642c82ff9388650e','55a7e3eb6c906de891f8f06a107754427dd3be79')
        source = source.replace('DURATION_SECONDS = 60.0','DURATION_SECONDS = 31.0')
        source = source.replace('/kaggle/working/phowhisper_diagnostics','/kaggle/working/phowhisper_medium_reference31')
        source = source.replace('A_pipeline25_auto','G_medium25_auto').replace('B_pipeline25_vi','H_medium25_vi').replace('C_direct20_vi_greedy','I_medium_direct20_vi')
        nb['cells'][index] = cell(current['cell_type'],source)
    nb['cells'][0] = cell('markdown', '''
        # PhoWhisper-medium: đối chứng cuối trên 0–31 giây

        Cùng audio và quy trình với đối chứng PhoWhisper-base; thay checkpoint
        pretrained và processor tương ứng. G: pipeline25 auto; H: pipeline25 vi;
        I: generate từng đoạn 20 giây vi, greedy. Reference không có trong notebook
        và chỉ dùng chấm tại local sau khi tải output. Không fine-tune hay prompt
        thuật ngữ. Chưa tự thay model của demo/baseline.
        ''')
    metadata.update(id='quyetlengoc/kltn-phowhisper-medium31-20261105',
                    title='KLTN PhoWhisper Medium31 20261105',code_file='phowhisper-medium31.ipynb')
    DEST.mkdir(parents=True,exist_ok=True)
    for name,data in [('phowhisper-medium31.ipynb',nb),('kernel-metadata.json',metadata)]:
        (DEST/name).write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print('Medium comparison built, code cells compile, no reference text included.')


if __name__=='__main__':
    main()

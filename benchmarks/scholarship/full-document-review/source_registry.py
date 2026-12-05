"""수집 출처 등록부(실험 v1, 2026-12-05). 도메인만 보고 공개 지식으로 작성했고, 정답 파일은 보지 않았다.
제품이 어느 게시판을 수집했는지 아는 것과 같은 정보다. 확실하지 않은 도메인은 넣지 않았다."""
from urllib.parse import urlsplit
UNIV = {
 "silla.ac.kr":"신라대학교","korea.ac.kr":"고려대학교","pusan.ac.kr":"부산대학교","uos.ac.kr":"서울시립대학교",
 "hallym.ac.kr":"한림대학교","hufs.ac.kr":"한국외국어대학교","snu.ac.kr":"서울대학교","hanyang.ac.kr":"한양대학교",
 "inu.ac.kr":"인천대학교","dankook.ac.kr":"단국대학교","kookmin.ac.kr":"국민대학교","khu.ac.kr":"경희대학교",
 "mokpo.ac.kr":"국립목포대학교","knou.ac.kr":"한국방송통신대학교","dongduk.ac.kr":"동덕여자대학교","ajou.ac.kr":"아주대학교",
 "ulsan.ac.kr":"울산대학교","gwnu.ac.kr":"강릉원주대학교","jbnu.ac.kr":"전북대학교","inha.ac.kr":"인하대학교",
 "cnu.ac.kr":"충남대학교","pknu.ac.kr":"국립부경대학교","jj.ac.kr":"전주대학교","kau.ac.kr":"한국항공대학교",
 "cau.ac.kr":"중앙대학교","knu.ac.kr":"경북대학교","gnu.ac.kr":"경상국립대학교","jnu.ac.kr":"전남대학교",
 "ssu.ac.kr":"숭실대학교","dongguk.edu":"동국대학교","dongguk.ac.kr":"동국대학교","changwon.ac.kr":"국립창원대학교",
 "cku.ac.kr":"가톨릭관동대학교","csu.ac.kr":"총신대학교","daewon.ac.kr":"대원대학교","deu.ac.kr":"동의대학교",
 "gachon.ac.kr":"가천대학교","hanseo.ac.kr":"한서대학교","hs.ac.kr":"한신대학교","inhatc.ac.kr":"인하공업전문대학",
 "karts.ac.kr":"한국예술종합학교","knsu.ac.kr":"한국체육대학교","konkuk.ac.kr":"건국대학교","kookje.ac.kr":"국제대학교",
 "kunsan.ac.kr":"국립군산대학교","kw.ac.kr":"광운대학교","kyungnam.ac.kr":"경남대학교","mju.ac.kr":"명지대학교",
 "sejong.ac.kr":"세종대학교","seoultech.ac.kr":"서울과학기술대학교","skku.edu":"성균관대학교","smu.ac.kr":"상명대학교",
 "sogang.ac.kr":"서강대학교","sungshin.ac.kr":"성신여자대학교","swu.ac.kr":"서울여자대학교","syu.ac.kr":"삼육대학교",
 "yonsei.ac.kr":"연세대학교","ysbkeng21.org":"연세대학교","yu.ac.kr":"영남대학교","chosun.ac.kr":"조선대학교",
 "dit.ac.kr":"동의과학대학교","dongseo.ac.kr":"동서대학교","ewha.ac.kr":"이화여자대학교","snue.ac.kr":"서울교육대학교",
 "gknu.ac.kr":"국립경국대학교","jwu.ac.kr":"중원대학교","hongik.ac.kr":"홍익대학교","hknu.ac.kr":"한경국립대학교","tu.ac.kr":"동명대학교",
}
GOV = {"inje.go.kr":"강원특별자치도 인제군","uljin.go.kr":"경상북도 울진군","yeongju.go.kr":"경상북도 영주시"}
ORG = {"happypaju.or.kr":"(재)파주시행복장학회","hssf.or.kr":None,"seoulfuture.or.kr":"서울미래인재재단","ponychung.org":"포니정재단"}

def lookup(url):
    h = urlsplit(url).hostname or ""
    for table, kind in ((UNIV, "대학 게시판"), (GOV, "지방자치단체 누리집"), (ORG, "재단 누리집")):
        for d, name in table.items():
            if (h == d or h.endswith("." + d)) and name:
                return kind, name
    return None

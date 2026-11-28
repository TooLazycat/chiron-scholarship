/* Project an approved public MCP detail response into short, citable text spans.
   The caller supplies listing identity and the time at which this detail was read.
   The original response and any contact information are not written to disk. */
"use strict";

function projectDetail(list, detail, readAt) {
  const norm = (s) => String(s || "").replace(/\s+/gu, " ").trim();
  const titleKey = (s) => norm(s).normalize("NFKC").replace(/(?:새글|new)\s*$/iu, "").toLowerCase().replace(/[^\p{L}\p{N}]/gu, "");
  const unsafe = /@|https?:\/\/|\b0\d{1,2}[- )]+\d{3,4}[- ]+\d{4}\b|\d{6}[- ]?[1-4]\d{6}|전화번호|담당자|문의처|교수님|개인정보 수집|담당교수|학번|계좌번호|\b010\d{8}\b/u;
  const inha = list.policy === "inha";
  const o = inha ? detail.notice : detail.opportunity;
  const fail = (code) => ({outcome:code});
  if (!o || (inha && o.detail_failure)) return fail("DETAIL_FAILED");
  if (o.url !== list.url || (o.source_id || o.source) !== list.source_id || titleKey(list.title) !== titleKey(o.title)) return fail("IDENTITY_UNCONFIRMED");
  if (!list.official_url || ((!inha && o.official_url) && o.official_url!==list.official_url) || unsafe.test(o.title)) return fail("OFFICIAL_IDENTITY_UNCONFIRMED");
  const raw = inha ? o.content : detail.detail_text;
  if (!raw || raw.length < 32) return fail("BODY_UNCONFIRMED");
  const lines = raw.split(/\r?\n/u).map(norm);
  const title = norm(o.title);
  const titleSeen = lines.some(line => titleKey(line).includes(titleKey(title)));
  // The source-specific parsers return the selected posting heading independently of the body.
  const sectionOnly = inha || ["sk-careers"].includes(list.source_id);
  if (!titleSeen && !sectionOnly) return fail("BODY_IDENTITY_UNCONFIRMED");
  const firstTitle = lines.findIndex(line => titleKey(line)===titleKey(title));
  const start = Math.max(firstTitle,0);
  let stop = Math.min(lines.length,start+190);
  for (let i=start+3;i<stop;i++) if (/^(?:이전글|다음글|다른 채용공고|관련 공고|관련 채용공고|추천 채용공고|목록으로|유사한 채용공고)(?:$|\s*[:：])/u.test(lines[i])){stop=i;break;}
  const dateLabel=/(?:원서\s*접수(?:\s*(?:기한|기간|일정|마감))?|접수\s*(?:기간|기한|마감(?:일)?|일정)|신청\s*(?:기간|기한|마감(?:일)?)|모집\s*(?:기간|기한|마감(?:일)?)|지원서?\s*(?:접수기간|접수기한|마감(?:일)?)|마감일(?:시)?)/u;
  const eligibilityLabel=/(?:응시\s*(?:자격|요건)|지원\s*(?:자격|요건|대상)|자격\s*(?:요건|기준)|자격요건|학력\s*(?:요건|정보)|신청\s*(?:자격|대상)|참가\s*(?:자격|대상)|교육\s*대상)/u;
  const qualification=/(?:학력무관|학력\s*무관|학력\s*:|대학|재학|졸업|휴학|청년|전공|경력|소지|거주|소속|현직|재직|이상|이하|미만|연령|자격증|제한\s*없|가능한\s*자|장애인|어학|근무\s*가능|지원서\s*제출)/u;
  const proofLabel=/(?:모집\s*분야|채용\s*(?:인원|직급|분야|형태|구분)|고용형태|직무내용|담당\s*업무|수행\s*업무|담당\s*업무\s*및\s*역할|신청\s*방법|접수\s*방법|선발\s*인원|모집\s*인원|교육\s*기간|교육\s*대상|대상\s*및\s*인원|모집\s*대상|Who We're Looking For|What You'll Do|근무\s*분야)/iu;
  const dateIndicator=/(?:20\d{2}\s*[.년/\-]\s*\d{1,2}|\d{2}\.\d{1,2}\.\d{1,2}|\d{1,2}\s*월\s*\d{1,2}\s*일|상시\s*모집|채용\s*시\s*마감|선착순\s*마감)/u;
  const nextLabel=/(?:활동\s*기간|교육\s*기간|접수\s*방법|참가\s*대상|지원\s*대상|우대\s*사항|전형\s*일정|운영\s*기간|문의\s*처|첨부\s*파일|근무\s*기간|신청\s*방법|채용\s*인원)/u;
  function pick(label,accept,kind,maxChars) {
    for(let i=start;i<stop;i++){
      let s=lines[i], m=label.exec(s); if(!m)continue;
      if(s.length>250 && m.index>0 && !/^[\s\d.)*○□▶·\-]*$/u.test(s.slice(0,m.index)) && kind==="fact") continue;
      let text=s.slice(m.index);
      let last=i;
      // Join at most three contiguous visible lines. Drop the next unrelated field boundary.
      while(last+1<stop && last-i<3 && text.length<maxChars && !accept(text.slice(m[0].length))) {
        const next=lines[last+1];
        if(!next || unsafe.test(next) || (nextLabel.test(next.slice(0,15)) && !accept(next))) break;
        text+=" "+next; last++;
      }
      let tail=text.slice(m[0].length);
      const boundary=nextLabel.exec(tail); if(boundary && boundary.index>0)tail=tail.slice(0,boundary.index);
      const secondary=/\bhttps?:|※|[|]|문의처|담당자|전화번호|이메일|연락처|작성자/u.exec(tail);
      if(secondary) tail=tail.slice(0,secondary.index);
      // Keep only a short contiguous source span. If a date is clipped, abstain during extraction.
      text=norm((m[0]+tail).slice(0,maxChars));
      if(!unsafe.test(text) && accept(text.slice(m[0].length)) && text.length>m[0].length+1) {
        return {text,first_line:i+1,last_line:last+1};
      }
    }
    return null;
  }
  const deadline=pick(dateLabel,s=>dateIndicator.test(s),"deadline",105);
  const eligibility=pick(eligibilityLabel,s=>qualification.test(s)&&!/^[\s:：]*(?:첨부|상세\s*내용\s*참고|채용공고문\s*참조)/u.test(s),"eligibility",96);
  const fact=pick(proofLabel,s=>s.replace(/^[\s:：()\-]+/u,"").length>=3 && !/^(?:\s*[:：]?\s*)(?:정보|분야|본문|메뉴|더보기|공고명|기관명|조회)/u.test(s),"fact",76);
  const titleLooksLikeSelection=/(모집|채용|인턴|공모전|경진대회|장학생|장학금\s*(?:신청|선발)|지원자\s*접수|채용|인재\s*영입|공개채용)/u.test(title);
  const officialProgram=list.source_id==="sesac" && /오프라인|모집중|모집기간/u.test(raw);
  const explicitEmployer=["naver-careers","sk-careers","doosan-careers","job-alio","gojobs"].includes(list.source_id);
  if(!titleLooksLikeSelection && !officialProgram && !explicitEmployer && !(deadline&&eligibility))return fail("RECRUITMENT_UNCONFIRMED");
  if(!deadline&&!eligibility&&!fact) return fail("NO_SUPPORTING_BODY_SPAN");
  if(/결과\s*발표|합격자\s*(?:발표|명단|안내)|합격\s*공고|채용\s*제도|공지사항\s*목록/u.test(title)) return fail("NOT_A_RECRUITMENT");
  return {outcome:"OBSERVED",source_id:list.source_id,portal:inha?"inha_public_notice_mcp":"opportunity_radar_mcp",title,url:list.official_url,source_detail_url:o.url,checked_at:readAt,
          identity_basis:titleSeen?"matched_listing_and_body_title":"matched_source_specific_detail_title_and_body",
          gateway_detail_time:(!inha && detail.fetched_at)||null,projection_truncated:!inha ? !!detail.detail_truncated : null,
          recruitment_span:fact,deadline_span:deadline,eligibility_span:eligibility};
}

if(typeof module!=="undefined") module.exports={projectDetail};

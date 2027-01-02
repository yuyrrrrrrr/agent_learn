<template>
  <div class="resume-preview-shell">
    <div
      v-if="!resume || !resume.name"
      class="empty-preview"
    >
      暂无优化后的结构化简历数据
    </div>
    <div
      v-else
      class="sheet"
      :class="[
        `layout-${theme.layout}`,
        `header-${theme.headerStyle}`,
        `sec-${theme.sectionStyle}`,
      ]"
      :style="cssVars"
    >
      <!-- ========== 左侧边栏布局 ========== -->
      <template v-if="theme.layout === 'sidebar'">
        <aside class="side">
          <div class="side-block">
            <div class="side-title">联系方式</div>
            <div v-for="item in contacts" :key="item.label" class="side-line">
              <span class="side-label">{{ item.label }}：</span>{{ item.value }}
            </div>
          </div>

          <div v-if="skillGroups.length" class="side-block">
            <div class="side-title">专业技能</div>
            <div v-for="group in skillGroups" :key="group.category" class="side-skill-group">
              <div class="side-skill-cat">{{ group.category }}</div>
              <div class="side-skill-items">{{ group.items.join(' · ') }}</div>
            </div>
          </div>

          <div v-if="resume.education?.length" class="side-block">
            <div class="side-title">教育经历</div>
            <div v-for="(edu, i) in resume.education" :key="i" class="side-edu">
              <div class="side-bold">{{ edu.school }}</div>
              <div>{{ [edu.major, edu.degree].filter(Boolean).join(' · ') }}</div>
              <div>{{ edu.duration }}<template v-if="edu.gpa"> · GPA {{ edu.gpa }}</template></div>
            </div>
          </div>

          <div v-if="certAndAwards.length" class="side-block">
            <div class="side-title">证书与荣誉</div>
            <div v-for="item in certAndAwards" :key="item" class="side-line">· {{ item }}</div>
          </div>
        </aside>

        <main class="main">
          <header class="main-head">
            <h1>{{ resume.name }}</h1>
            <div class="target-line">
              {{ resume.target_position }}
              <template v-if="resume.years_of_experience"> | {{ resume.years_of_experience }}</template>
            </div>
            <div class="rule" />
          </header>

          <section v-if="resume.self_intro" class="sec">
            <div class="sec-title">个人简介</div>
            <p class="para">{{ resume.self_intro }}</p>
          </section>

          <section v-if="resume.work_experience?.length" class="sec">
            <div class="sec-title">工作经历</div>
            <div v-for="(work, i) in resume.work_experience" :key="i" class="entry">
              <div class="entry-head">
                <b>{{ work.company }}</b>
                <span class="date">{{ work.duration }}</span>
              </div>
              <div class="entry-sub accent">
                {{ [work.position, work.location].filter(Boolean).join(' | ') }}
              </div>
              <div v-if="work.tech_stack?.length" class="entry-tech">技术栈：{{ work.tech_stack.join(' · ') }}</div>
              <p v-if="work.description" class="para">{{ work.description }}</p>
              <ul v-if="work.highlights?.length" class="bullets">
                <li v-for="(item, j) in work.highlights" :key="j">{{ item }}</li>
              </ul>
            </div>
          </section>

          <section v-if="resume.projects?.length" class="sec">
            <div class="sec-title">项目经历</div>
            <div v-for="(proj, i) in resume.projects" :key="i" class="entry">
              <div class="entry-head">
                <b>{{ proj.name }}</b>
                <span class="date">{{ proj.duration }}</span>
              </div>
              <div class="entry-sub accent">
                担任角色：{{ proj.role }}
                <template v-if="proj.tech_stack?.length"> | 技术栈：{{ proj.tech_stack.join(' · ') }}</template>
              </div>
              <p v-if="proj.description" class="para">{{ proj.description }}</p>
              <template v-if="proj.challenges?.length">
                <div class="mini-title">难点与解决方案：</div>
                <ul class="bullets">
                  <li v-for="(item, j) in proj.challenges" :key="j">{{ item }}</li>
                </ul>
              </template>
              <template v-if="proj.highlights?.length">
                <div class="mini-title">核心亮点：</div>
                <ul class="bullets">
                  <li v-for="(item, j) in proj.highlights" :key="j">{{ item }}</li>
                </ul>
              </template>
            </div>
          </section>
        </main>
      </template>

      <!-- ========== 单栏 / 时间轴 / 居中布局 ========== -->
      <template v-else>
        <!-- 色块页眉 -->
        <header v-if="theme.headerStyle === 'band'" class="head-band">
          <h1>{{ resume.name }}</h1>
          <div class="band-target">
            {{ resume.target_position }}
            <template v-if="resume.years_of_experience"> | 工作年限：{{ resume.years_of_experience }}</template>
          </div>
          <div class="band-contact">{{ contactLine }}</div>
        </header>

        <!-- 居中页眉 -->
        <header v-else-if="theme.headerStyle === 'center'" class="head-center">
          <h1>{{ resume.name }}</h1>
          <div class="center-target">
            {{ resume.target_position }}
            <template v-if="resume.years_of_experience"> · {{ resume.years_of_experience }}</template>
          </div>
          <div class="center-contact">{{ contactLine }}</div>
          <div class="center-rule" />
        </header>

        <!-- 左右分栏页眉 -->
        <header v-else-if="theme.headerStyle === 'split'" class="head-split">
          <div>
            <h1>{{ resume.name }}</h1>
            <div class="split-target">{{ resume.target_position }}</div>
          </div>
          <div class="split-contact">
            <div v-for="item in contacts" :key="item.label">{{ item.value }}</div>
          </div>
        </header>

        <!-- 下划线页眉（默认 / 时间轴 / 学术等） -->
        <header v-else class="head-underline">
          <h1>{{ resume.name }}</h1>
          <div class="under-target">
            {{ resume.target_position }}
            <template v-if="resume.years_of_experience"> | {{ resume.years_of_experience }}</template>
          </div>
          <div class="under-contact">{{ contactLine }}</div>
        </header>

        <div class="content">
          <section v-if="resume.self_intro" class="sec">
            <div class="sec-title">个人简介</div>
            <p class="para">{{ resume.self_intro }}</p>
          </section>

          <section v-if="resume.education?.length" class="sec">
            <div class="sec-title">教育经历</div>
            <div v-for="(edu, i) in resume.education" :key="i" class="entry">
              <div class="entry-head">
                <b>{{ edu.school }}</b>
                <span class="date">{{ edu.duration }}</span>
              </div>
              <div class="entry-sub">
                {{ [edu.major, edu.degree].filter(Boolean).join(' · ') }}
                <template v-if="edu.gpa"> · GPA：{{ edu.gpa }}</template>
              </div>
            </div>
          </section>

          <section v-if="skillGroups.length" class="sec">
            <div class="sec-title">专业技能</div>
            <div v-for="group in skillGroups" :key="group.category" class="skill-line">
              <b>{{ group.category }}：</b>{{ group.items.join(' · ') }}
            </div>
          </section>

          <section v-if="resume.work_experience?.length" class="sec">
            <div class="sec-title">工作经历</div>
            <div v-for="(work, i) in resume.work_experience" :key="i" class="entry">
              <div class="entry-head">
                <b>{{ work.company }}</b>
                <span class="date">{{ work.duration }}</span>
              </div>
              <div class="entry-sub accent">
                {{ [work.position, work.location].filter(Boolean).join(' | ') }}
              </div>
              <div v-if="work.tech_stack?.length" class="entry-tech">技术栈：{{ work.tech_stack.join(' · ') }}</div>
              <p v-if="work.description" class="para">{{ work.description }}</p>
              <ul v-if="work.highlights?.length" class="bullets">
                <li v-for="(item, j) in work.highlights" :key="j">{{ item }}</li>
              </ul>
            </div>
          </section>

          <section v-if="resume.projects?.length" class="sec">
            <div class="sec-title">项目经历</div>
            <div v-for="(proj, i) in resume.projects" :key="i" class="entry">
              <div class="entry-head">
                <b>{{ proj.name }}</b>
                <span class="date">{{ proj.duration }}</span>
              </div>
              <div class="entry-sub accent">
                担任角色：{{ proj.role }}
                <template v-if="proj.tech_stack?.length"> | 技术栈：{{ proj.tech_stack.join(' · ') }}</template>
              </div>
              <p v-if="proj.description" class="para">{{ proj.description }}</p>
              <template v-if="proj.challenges?.length">
                <div class="mini-title">难点与解决方案：</div>
                <ul class="bullets">
                  <li v-for="(item, j) in proj.challenges" :key="j">{{ item }}</li>
                </ul>
              </template>
              <template v-if="proj.highlights?.length">
                <div class="mini-title">核心亮点：</div>
                <ul class="bullets">
                  <li v-for="(item, j) in proj.highlights" :key="j">{{ item }}</li>
                </ul>
              </template>
            </div>
          </section>

          <section v-if="certAndAwards.length" class="sec">
            <div class="sec-title">证书与荣誉</div>
            <ul class="bullets">
              <li v-for="item in certAndAwards" :key="item">{{ item }}</li>
            </ul>
          </section>
        </div>
      </template>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import type { OptimizedResume, SkillGroup } from '@/api/resumeOpt'
import { getTemplateTheme } from '@/utils/resumeTemplateThemes'

const props = defineProps<{
  resume: OptimizedResume | null
  templateId?: string | null
}>()

const theme = computed(() => getTemplateTheme(props.templateId))

// 把模板主题色注入 CSS 变量，样式随所选模板切换
const cssVars = computed<Record<string, string>>(() => ({
  '--primary': theme.value.primary,
  '--accent': theme.value.accent,
  '--bg': theme.value.background,
  '--text': theme.value.text,
  '--muted': theme.value.muted,
  '--sidebar-bg': theme.value.sidebarBg || theme.value.primary,
  '--sidebar-text': theme.value.sidebarText || '#fff',
  '--sidebar-muted': theme.value.sidebarMuted || '#cbd5e1',
  '--sidebar-accent': theme.value.accent,
  '--font-family': theme.value.fontFamily || '"Microsoft YaHei", "PingFang SC", sans-serif',
}))

const contacts = computed(() => {
  const r = props.resume
  if (!r) return []
  return [
    { label: '电话', value: r.phone },
    { label: '邮箱', value: r.email },
    { label: '城市', value: r.location },
    { label: '主页', value: r.github },
  ].filter(item => !!item.value) as Array<{ label: string; value: string }>
})

const contactLine = computed(() => contacts.value.map(item => item.value).join('   |   '))

const skillGroups = computed<SkillGroup[]>(() => {
  const r = props.resume
  if (!r) return []
  if (r.skills?.length) return r.skills.filter(g => g.items?.length || g.category)
  if (r.skills_list?.length) return [{ category: '技能', items: r.skills_list }]
  return []
})

const certAndAwards = computed(() => {
  const r = props.resume
  if (!r) return []
  return [...(r.certificates ?? []), ...(r.awards ?? [])].filter(Boolean)
})
</script>

<style scoped>
.resume-preview-shell {
  background: #eef1f6;
  border-radius: 12px;
  padding: 14px;
  max-height: 760px;
  overflow-y: auto;
}
.empty-preview {
  min-height: 420px;
  display: flex;
  align-items: center;
  justify-content: center;
  color: #9aa1b2;
  font-size: 13px;
}
.sheet {
  max-width: 760px;
  min-height: 680px;
  margin: 0 auto;
  background: var(--bg);
  color: var(--text);
  font-family: var(--font-family);
  font-size: 12.5px;
  line-height: 1.6;
  box-shadow: 0 4px 18px rgba(15, 23, 42, .12);
  border-radius: 4px;
  overflow: hidden;
}
h1 { margin: 0; font-size: 25px; letter-spacing: .5px; }
.para { margin: 4px 0; white-space: pre-wrap; }
.accent { color: var(--accent); }
.bullets { margin: 3px 0 0; padding-left: 17px; }
.bullets li { margin: 2px 0; }
.mini-title { margin-top: 5px; font-weight: 700; color: var(--primary); }
.content { padding: 16px 26px 24px; }
.sec { margin-bottom: 14px; }
.sec-title { display: flex; align-items: center; gap: 7px; font-weight: 700; font-size: 14px; color: var(--primary); margin-bottom: 7px; }
.entry { margin-bottom: 10px; }
.entry-head { display: flex; justify-content: space-between; gap: 10px; align-items: baseline; font-size: 13px; }
.entry-head b { color: var(--primary); }
.date { color: var(--muted); font-size: 11px; white-space: nowrap; }
.entry-sub { font-size: 12px; font-weight: 600; margin-top: 1px; }
.entry-tech { font-size: 11.5px; color: var(--muted); margin-top: 1px; }
.skill-line { margin: 3px 0; }

/* ── 页眉样式 ── */
.head-band { background: var(--primary); color: #fff; padding: 20px 26px 18px; border-bottom: 3px solid var(--accent); }
.head-band h1 { color: #fff; }
.band-target { margin-top: 6px; color: var(--accent); font-size: 12.5px; font-weight: 600; }
.band-contact { margin-top: 8px; color: rgba(255, 255, 255, .78); font-size: 11px; }
.head-center { text-align: center; padding: 22px 26px 10px; }
.head-center h1 { color: var(--primary); }
.center-target { margin-top: 5px; color: var(--accent); font-size: 12.5px; }
.center-contact { margin-top: 5px; color: var(--muted); font-size: 11px; }
.center-rule { margin: 10px auto 0; width: 72px; height: 2px; background: var(--accent); }
.head-split { display: flex; justify-content: space-between; align-items: flex-end; gap: 14px; padding: 20px 26px 12px; border-bottom: 2px solid var(--accent); }
.head-split h1 { color: var(--primary); }
.split-target { margin-top: 4px; color: var(--accent); font-size: 12.5px; }
.split-contact { text-align: right; font-size: 11px; color: var(--muted); line-height: 1.7; }
.head-underline { padding: 20px 26px 0; }
.head-underline h1 { color: var(--primary); }
.under-target { margin-top: 4px; color: var(--accent); font-size: 12.5px; }
.under-contact { margin-top: 4px; color: var(--muted); font-size: 11px; }
.head-underline::after { content: ''; display: block; margin-top: 10px; height: 2px; background: var(--accent); }

/* ── 小节标题样式：bar / underline / pill / center / timeline ── */
.sec-bar .sec-title { border-bottom: 1px solid var(--accent); padding-bottom: 4px; }
.sec-bar .sec-title::before { content: ''; width: 4px; height: 14px; background: var(--accent); border-radius: 1px; }
.sec-underline .sec-title { display: inline-flex; flex-direction: column; align-items: flex-start; gap: 4px; }
.sec-underline .sec-title::after { content: ''; width: 38px; height: 2px; background: var(--accent); }
.sec-pill .sec-title { display: inline-flex; background: var(--primary); color: #fff; padding: 3px 12px; border-radius: 2px; font-size: 12.5px; }
.sec-pill .sec::after, .sec-pill .sec-title { margin-bottom: 8px; }
.sec-center .sec-title { justify-content: center; border-bottom: none; }
.sec-center .sec-title::after { content: ''; position: absolute; }
.sec-center .sec-title { position: relative; padding-bottom: 5px; }
.sec-center .sec-title { box-shadow: 0 2px 0 -1px var(--accent); }
.sec-timeline .sec-title::before { content: ''; width: 8px; height: 8px; border-radius: 50%; background: var(--accent); }
.sec-timeline .sec-title { border-bottom: 1px solid var(--accent); padding-bottom: 4px; }
.sec-timeline .entry { border-left: 1px solid #e2e8f0; padding-left: 14px; position: relative; }
.sec-timeline .entry::before { content: ''; position: absolute; left: -4.5px; top: 6px; width: 8px; height: 8px; border-radius: 50%; background: var(--accent); }

/* ── 左侧边栏布局 ── */
.sheet.layout-sidebar { display: flex; padding: 0; }
.layout-sidebar .side {
  width: 175px;
  flex-shrink: 0;
  background: var(--sidebar-bg);
  color: var(--sidebar-text);
  padding: 22px 14px;
  font-size: 11px;
  line-height: 1.65;
}
.layout-sidebar .side-block { margin-bottom: 16px; }
.layout-sidebar .side-title {
  font-size: 12.5px;
  font-weight: 700;
  color: var(--sidebar-accent);
  border-bottom: 1px solid rgba(148, 163, 184, .45);
  padding-bottom: 4px;
  margin-bottom: 7px;
}
.layout-sidebar .side-line { color: var(--sidebar-text); word-break: break-all; }
.layout-sidebar .side-label { color: var(--sidebar-muted); }
.layout-sidebar .side-skill-cat { font-weight: 700; color: var(--sidebar-text); }
.layout-sidebar .side-skill-items { color: var(--sidebar-muted); margin-bottom: 5px; word-break: break-word; }
.layout-sidebar .side-edu { margin-bottom: 7px; color: var(--sidebar-muted); }
.layout-sidebar .side-bold { color: var(--sidebar-text); font-weight: 700; }
.layout-sidebar .main { flex: 1; min-width: 0; padding: 20px 22px 24px; }
.layout-sidebar .main-head h1 { color: var(--primary); }
.target-line { margin-top: 4px; color: var(--accent); font-size: 12.5px; }
.layout-sidebar .rule { margin-top: 9px; height: 2px; background: var(--accent); }
.layout-sidebar .sec { margin-top: 14px; }
</style>

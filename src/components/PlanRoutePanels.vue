<script setup lang="ts">
import {computed} from 'vue';
import {CalendarDays, ChevronDown, Route} from 'lucide-vue-next';
import {planScope, type PlanSnapshot} from '../planCache';
import {proposalDate} from '../learningProposal';
import {currentPlanStage} from '../studyPlan';
import LearningProposalView from './LearningProposalView.vue';
import LearningWeekCalendar from './LearningWeekCalendar.vue';

const props = defineProps<{ledger:PlanSnapshot; routeOnly?:boolean}>();
const proposal = computed(() => props.ledger.learning_proposal);
const panels = computed(() => planScope(props.ledger.goal.study_set_id, props.ledger.goal.id).panels);
const routeOpen = computed(() => panels.value.route ?? props.routeOnly);
const current = computed(() => currentPlanStage(props.ledger));
</script>

<template>
  <div v-if="proposal" class="plan-secondary">
    <details class="plan-fold date-route-details" :open="routeOpen"
      @toggle="panels.route = ($event.currentTarget as HTMLDetailsElement).open">
      <summary class="plan-fold-heading">
        <span class="plan-fold-icon"><Route :size="18"/></span>
        <strong>完整阶段路线</strong><small>{{ proposal.stages.length }} 个阶段</small>
        <span class="plan-fold-action" aria-hidden="true">{{ routeOpen ? '收起' : '展开' }}<ChevronDown :size="15"/></span>
      </summary>
      <LearningProposalView :data="proposal" route-only plan-page>
        <section aria-label="全周期路线表">
          <ol class="plan-route-timeline">
            <li v-for="(stage,index) in proposal.stages" :key="index + ':' + stage.name">
              <details class="plan-route-node">
                <summary :aria-current="stage === current ? 'step' : undefined">
                  <span class="plan-route-dot" aria-hidden="true"/>
                  <span class="plan-route-name">{{ stage.name }}<small v-if="stage === current">当前阶段</small></span>
                  <span v-if="!proposal.undated_route" class="plan-route-date">{{ ledger.stages?.[index]?.scheduled_start_date || proposalDate(proposal.goal.start_date, stage.start_day) }} — {{ ledger.stages?.[index]?.scheduled_end_date || proposalDate(proposal.goal.start_date, stage.end_day) }}</span>
                  <ChevronDown class="plan-route-arrow" :size="16"/>
                </summary>
                <p>{{ stage.focus }}</p>
              </details>
            </li>
          </ol>
        </section>
      </LearningProposalView>
    </details>
    <details v-if="!routeOnly" class="plan-fold plan-week-access" :open="panels.week"
      @toggle="panels.week = ($event.currentTarget as HTMLDetailsElement).open">
      <summary class="plan-fold-heading" @click.prevent="panels.week = !panels.week">
        <span class="plan-fold-icon"><CalendarDays :size="18"/></span>
        <strong>每周任务日历</strong>
        <span class="plan-fold-action" aria-hidden="true">{{ panels.week ? '收起' : '展开' }}<ChevronDown :size="15"/></span>
      </summary>
      <Transition name="plan-week">
        <LearningWeekCalendar v-if="panels.week" :data="proposal" :ledger="ledger" :calendar="ledger.learning_calendar"
          :goal-id="ledger.goal.id" :set-id="ledger.goal.study_set_id"/>
      </Transition>
    </details>
  </div>
</template>

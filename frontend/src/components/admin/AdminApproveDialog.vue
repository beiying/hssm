<script setup lang="ts">
import { ref, watch } from 'vue'
import { ElMessage } from 'element-plus'

const props = defineProps<{ modelValue: boolean; entityLabel: string }>()
const emit = defineEmits<{
  (e: 'update:modelValue', v: boolean): void
  (e: 'confirm', evidenceRef: string, note: string): void
}>()

const evidenceRef = ref('')
const note = ref('')

watch(
  () => props.modelValue,
  (open) => {
    if (open) {
      evidenceRef.value = ''
      note.value = ''
    }
  },
)

function handleConfirm(): void {
  if (!evidenceRef.value.trim()) {
    ElMessage.warning('审批凭证号必填（对应 D 系列交付凭证）')
    return
  }
  emit('confirm', evidenceRef.value.trim(), note.value.trim())
  emit('update:modelValue', false)
}
</script>

<template>
  <el-dialog
    :model-value="modelValue"
    :title="`转正：${entityLabel}`"
    width="500px"
    @update:model-value="emit('update:modelValue', $event)"
  >
    <el-alert
      type="warning"
      :closable="false"
      show-icon
      title="转正单向不可逆"
      description="转正后该资产不再标注演示态。审批凭证号将记入转正台账（approval_records），与审计双留痕。"
    />
    <el-form label-width="90px" style="margin-top: 16px">
      <el-form-item label="凭证号" required>
        <el-input v-model="evidenceRef" placeholder="如 D04-2026-001（D 系列交付凭证）" maxlength="200" />
      </el-form-item>
      <el-form-item label="备注">
        <el-input v-model="note" type="textarea" :rows="2" maxlength="1000" placeholder="可选" />
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button @click="emit('update:modelValue', false)">取消</el-button>
      <el-button type="primary" @click="handleConfirm">确认转正</el-button>
    </template>
  </el-dialog>
</template>

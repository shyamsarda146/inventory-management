<template>
  <div class="restocking">
    <div class="page-header">
      <h2>{{ t('restocking.title') }}</h2>
      <p>{{ t('restocking.description') }}</p>
    </div>

    <div class="card budget-card">
      <div class="card-header">
        <h3 class="card-title">{{ t('restocking.budget') }}</h3>
        <span class="budget-value">{{ currencySymbol }}{{ budget.toLocaleString() }}</span>
      </div>
      <input
        v-model.number="budget"
        type="range"
        min="0"
        max="500000"
        step="1000"
        class="budget-slider"
        @input="onBudgetChange"
      />
      <p class="budget-hint">{{ t('restocking.budgetHint') }}</p>
    </div>

    <div class="stats-grid">
      <div class="stat-card info">
        <div class="stat-label">{{ t('restocking.totalCost') }}</div>
        <div class="stat-value">{{ currencySymbol }}{{ totalCost.toLocaleString() }}</div>
      </div>
      <div class="stat-card success">
        <div class="stat-label">{{ t('restocking.remainingBudget') }}</div>
        <div class="stat-value">{{ currencySymbol }}{{ remainingBudget.toLocaleString() }}</div>
      </div>
    </div>

    <div v-if="orderMessage" class="banner success-banner">{{ orderMessage }}</div>
    <div v-if="orderError" class="banner error-banner">{{ orderError }}</div>

    <div v-if="loading" class="loading">{{ t('common.loading') }}</div>
    <div v-else-if="error" class="error">{{ t('common.error') }}: {{ error }}</div>
    <div v-else class="card">
      <div class="card-header">
        <h3 class="card-title">{{ t('restocking.recommended') }} ({{ items.length }})</h3>
        <button
          type="button"
          class="place-order-btn"
          :disabled="items.length === 0 || placing"
          @click="placeOrder"
        >
          {{ placing ? t('restocking.placing') : t('restocking.placeOrder') }}
        </button>
      </div>

      <div v-if="items.length === 0" class="empty-state">
        {{ t('restocking.noRecommendations') }}
      </div>

      <div v-else class="table-container">
        <table class="restocking-table">
          <thead>
            <tr>
              <th class="col-sku">{{ t('restocking.table.sku') }}</th>
              <th class="col-item">{{ t('restocking.table.item') }}</th>
              <th class="col-num">{{ t('restocking.table.quantity') }}</th>
              <th class="col-num">{{ t('restocking.table.unitCost') }}</th>
              <th class="col-num">{{ t('restocking.table.lineTotal') }}</th>
              <th class="col-num">{{ t('restocking.table.leadTime') }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="item in items" :key="item.item_sku">
              <td class="col-sku"><strong>{{ item.item_sku }}</strong></td>
              <td class="col-item">{{ item.item_name }}</td>
              <td class="col-num">{{ item.quantity }}</td>
              <td class="col-num">{{ currencySymbol }}{{ item.unit_cost.toLocaleString() }}</td>
              <td class="col-num"><strong>{{ currencySymbol }}{{ item.line_total.toLocaleString() }}</strong></td>
              <td class="col-num">{{ t('orders.leadTimeDays', { days: item.lead_time_days }) }}</td>
            </tr>
          </tbody>
        </table>
      </div>

      <p class="placeholder-note">{{ t('restocking.placeholderNote') }}</p>
    </div>
  </div>
</template>

<script>
import { ref, computed, onMounted, onBeforeUnmount } from 'vue'
import { api } from '../api'
import { useI18n } from '../composables/useI18n'

const DEBOUNCE_MS = 300

export default {
  name: 'Restocking',
  setup() {
    const { t, currentCurrency } = useI18n()

    const currencySymbol = computed(() => {
      return currentCurrency.value === 'JPY' ? '¥' : '$'
    })

    const budget = ref(100000)
    const items = ref([])
    const totalCost = ref(0)
    const remainingBudget = ref(0)
    const loading = ref(true)
    const error = ref(null)

    const placing = ref(false)
    const orderMessage = ref(null)
    const orderError = ref(null)

    // Debounce: each slider movement cancels the pending request and schedules a new one,
    // so dragging the slider triggers one fetch after the user pauses.
    let debounceTimer = null

    // Request id guards against out-of-order responses: a slow earlier response
    // must not overwrite the result of a newer budget.
    let requestId = 0

    const loadRecommendations = async () => {
      const currentRequest = ++requestId
      loading.value = true
      error.value = null
      try {
        const data = await api.getRestockingRecommendations(budget.value)
        if (currentRequest !== requestId) return
        items.value = data.items
        totalCost.value = data.total_cost
        remainingBudget.value = data.remaining_budget
      } catch (err) {
        if (currentRequest !== requestId) return
        error.value = err.message
      } finally {
        if (currentRequest === requestId) loading.value = false
      }
    }

    const onBudgetChange = () => {
      clearTimeout(debounceTimer)
      debounceTimer = setTimeout(loadRecommendations, DEBOUNCE_MS)
    }

    // Order placement is a separate action: it does not refetch recommendations.
    // The placing flag disables the button while the request is in flight, and
    // the previous success/error message is cleared before each attempt.
    const placeOrder = async () => {
      if (placing.value || items.value.length === 0) return
      placing.value = true
      orderMessage.value = null
      orderError.value = null
      try {
        const order = await api.placeRestockingOrder(
          items.value.map(i => ({ item_sku: i.item_sku, quantity: i.quantity }))
        )
        orderMessage.value = t('restocking.orderPlaced', {
          orderNumber: order.order_number,
          days: order.lead_time_days
        })
      } catch (err) {
        orderError.value = t('restocking.orderFailed', { error: err.message })
      } finally {
        placing.value = false
      }
    }

    onMounted(loadRecommendations)

    onBeforeUnmount(() => {
      clearTimeout(debounceTimer)
    })

    return {
      t,
      currencySymbol,
      budget,
      items,
      totalCost,
      remainingBudget,
      loading,
      error,
      placing,
      orderMessage,
      orderError,
      onBudgetChange,
      placeOrder
    }
  }
}
</script>

<style scoped>
.restocking {
  display: grid;
  gap: 1.5rem;
  padding: 0 16px;
  color: #0f172a;
}

.budget-card {
  display: grid;
  gap: 0.75rem;
}

.budget-value {
  font-size: 1.25rem;
  font-weight: 700;
  color: #0f172a;
}

.budget-slider {
  width: 100%;
  accent-color: #3b82f6;
  cursor: pointer;
}

.budget-hint {
  margin: 0;
  font-size: 0.813rem;
  color: #64748b;
}

.card-header {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 0.75rem;
}

.place-order-btn {
  padding: 0.5rem 1rem;
  border: none;
  border-radius: 6px;
  background: #2563eb;
  color: white;
  font-size: 0.875rem;
  font-weight: 600;
  cursor: pointer;
}

.place-order-btn:hover:not(:disabled) {
  background: #1d4ed8;
}

.place-order-btn:disabled {
  background: #cbd5e1;
  cursor: not-allowed;
}

.banner {
  padding: 0.75rem 1rem;
  border-radius: 6px;
  font-size: 0.875rem;
  font-weight: 500;
}

.success-banner {
  background: #d1fae5;
  color: #065f46;
  border: 1px solid #a7f3d0;
}

.error-banner {
  background: #fee2e2;
  color: #991b1b;
  border: 1px solid #fecaca;
}

.empty-state {
  padding: 2rem 1rem;
  text-align: center;
  color: #64748b;
  font-size: 0.875rem;
}

.restocking-table {
  width: 100%;
  min-width: 640px;
  border-collapse: collapse;
}

.restocking-table th,
.restocking-table td {
  padding: 0.625rem 0.75rem;
  border-bottom: 1px solid #f1f5f9;
  text-align: left;
  font-size: 0.875rem;
}

.restocking-table .col-num {
  text-align: right;
  white-space: nowrap;
}

.placeholder-note {
  margin: 1rem 0 0;
  font-size: 0.813rem;
  color: #64748b;
  font-style: italic;
}

@media (min-width: 768px) {
  .restocking {
    padding: 0;
  }
}
</style>

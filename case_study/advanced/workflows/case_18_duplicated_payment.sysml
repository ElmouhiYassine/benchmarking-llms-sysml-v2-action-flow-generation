private import ScalarValues::*;

package DuplicatedPaymentWorkflow {
    action def ProcessRequest {

        attribute isValid : Boolean;

        action collectRequest;
        action verifyRequest;
        action rejectRequest;
        action handlePayment;
        action scheduleShipment;
        action notifyCustomer;
        action reprocessPayment;

        first start then collectRequest;
        first collectRequest then verifyRequest;

        decide validityDecision;
        first verifyRequest then validityDecision;
        first validityDecision;
            if isValid then parallelFork;
            else rejectRequest;
        first rejectRequest then done;

        fork parallelFork;
        first parallelFork then handlePayment;
        first parallelFork then scheduleShipment;
        first handlePayment then reprocessPayment;

        join parallelJoin;
        first reprocessPayment then parallelJoin;
        first scheduleShipment then parallelJoin;
        first parallelJoin then notifyCustomer;
        first notifyCustomer then done;
    }
}
